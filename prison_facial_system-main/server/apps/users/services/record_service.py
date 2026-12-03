import logging
import base64
import uuid
import threading
from django.db import transaction
from apps.users.models import PrisonerArchive
from apps.users.repositories import RecordRepository
from .base_service import BaseService
from .photo_reminders import normalize_archive_photo_url, select_archive_portrait

logger = logging.getLogger(__name__)


def _run_video_generation_async(record_id):
    """在新线程中异步执行视频生成，不阻塞主线程"""
    from apps.users.tasks import generate_exit_video
    try:
        generate_exit_video(record_id)
    except Exception as e:
        logger.error(f"视频生成线程异常: record_id={record_id}, error={e}")


class RecordService(BaseService):

    @staticmethod
    def save_image(base64_data, prefix='photo'):
        if not base64_data:
            return ''  # 字段 NOT NULL，空值存空串而非 None

        # 如果是已存在的文件路径（包含 / 或 media/），直接返回
        if base64_data.startswith('/') or base64_data.startswith('media/'):
            return base64_data

        # 如果是URL，直接返回
        if base64_data.startswith('http'):
            return base64_data

        # 处理 base64 数据
        if ',' in base64_data:
            base64_data = base64_data.split(',')[1]

        try:
            image_data = base64.b64decode(base64_data)
            filename = f"{prefix}_{uuid.uuid4().hex}.jpg"
            filepath = f"media/faces/{filename}"

            import os
            from django.conf import settings
            full_path = os.path.join(settings.MEDIA_ROOT, 'faces', filename)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)

            with open(full_path, 'wb') as f:
                f.write(image_data)

            return f"/media/faces/{filename}"
        except Exception as e:
            logger.error(f"Failed to save image: {e}")
            return None

    @staticmethod
    def parse_datetime(value):
        """解析日期时间字符串，支持 'YYYY-MM-DD'、'YYYY-MM-DD HH:mm'、'YYYY-MM-DD HH:mm:ss' 格式"""
        if not value:
            return None
        from datetime import datetime
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d'):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
        return None

    @staticmethod
    def save_file(file):
        """保存上传的文件"""
        if not file:
            return None
        try:
            import os
            import uuid
            from django.conf import settings
            ext = os.path.splitext(file.name)[1]
            filename = f"attachment_{uuid.uuid4().hex}{ext}"
            filepath = f"media/attachments/{filename}"
            full_path = os.path.join(settings.MEDIA_ROOT, 'attachments', filename)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            with open(full_path, 'wb') as f:
                for chunk in file.chunks():
                    f.write(chunk)
            return f"/media/attachments/{filename}"
        except Exception as e:
            logger.error(f"Failed to save file: {e}")
            return None

    @staticmethod
    def create_exit_record(
        prisoner_no, prisoner_name, prisoner_photo, prison_area, prison_area_name,
        exit_date, reason, police_face, swat_face, armed_police_signature,
        operator_id, operator_name, hospital_name=None, attachments=None,
        start_time=None, end_time=None, police_name=None, swat_name=None,
        armed_police_face=None
    ):
        with transaction.atomic():
            # 保存武警签名为图片文件
            signature_path = RecordService.save_image(armed_police_signature, 'signature')

            record = RecordRepository.create(
                prisoner_no=prisoner_no,
                prisoner_name=prisoner_name,
                prisoner_photo=prisoner_photo,
                prison_area=prison_area,
                prison_area_name=prison_area_name,
                type='exit',
                exit_date=exit_date,
                reason=reason,
                police_face=police_face,
                police_name=police_name or operator_name,
                swat_face=swat_face,
                swat_name=swat_name or '',
                armed_police_signature=signature_path,
                armed_police_face=armed_police_face,
                operator_id=operator_id,
                operator_name=operator_name,
                hospital_name=hospital_name,
                status='completed',
                attachments=attachments or [],
                start_time=start_time,
                end_time=end_time,
                video_url='',
            )

            # 写入今日出监记录表（INSERT，用于首页统计）
            from apps.users.models import TodayExitRecord
            TodayExitRecord.objects.update_or_create(
                prisoner_no=prisoner_no,
                defaults={
                    'prisoner_name': prisoner_name,
                    'prison_area': prison_area,
                    'prison_area_name': prison_area_name,
                    'exit_reason': reason,
                    'exit_date': exit_date,
                }
            )

            # 仅刑满释放标记档案为已释放，其他出监原因不影响档案状态
            if reason == '刑满释放':
                from apps.users.models import PrisonerArchive
                PrisonerArchive.objects.filter(prisoner_no=prisoner_no).update(is_released=True, status='已释放')
                logger.info(f"刑满释放: 标记已释放 prisoner_no={prisoner_no}")

            logger.info(f"Exit record created: id={record.id}, prisoner={prisoner_no}, reason={reason}")

            # 异步生成视频（新线程，不阻塞主请求）
            transaction.on_commit(lambda: threading.Thread(
                target=_run_video_generation_async, args=(record.id,)).start())

            return True, '提交成功', {'id': record.id, 'status': record.status}

    @staticmethod
    def create_entry_record(
        prisoner_no, prisoner_name, prisoner_photo, prison_area, prison_area_name,
        entry_date, police_face, operator_id, operator_name, entry_status=None, abnormal_reason=None,
        start_time=None, end_time=None, police_name=None
    ):
        with transaction.atomic():
            # 查找该罪犯的最后一条出监记录
            exit_record = RecordRepository.get_last_exit_by_prisoner_no(prisoner_no)
            exit_reason = exit_record.reason if exit_record else None
            print(f'[入监DEBUG] prisoner_no={prisoner_no}, prison_area={prison_area}, exit_record={exit_record}, exit_reason={exit_reason}')

            record = RecordRepository.create(
                prisoner_no=prisoner_no,
                prisoner_name=prisoner_name,
                prisoner_photo=prisoner_photo,
                prison_area=prison_area,
                prison_area_name=prison_area_name,
                type='entry',
                entry_date=entry_date,
                police_face=police_face,
                police_name=police_name or operator_name,
                operator_id=operator_id,
                operator_name=operator_name,
                status=entry_status or 'normal',
                abnormal_reason=abnormal_reason or '',
                start_time=start_time,
                end_time=end_time,
                video_url='',
            )

            # 删除今日出监记录（回监 = 撤销出监）
            from apps.users.models import TodayExitRecord
            deleted_count, _ = TodayExitRecord.objects.filter(prisoner_no=prisoner_no).delete()
            print(f'[入监DEBUG] 删除出监记录: prisoner_no={prisoner_no}, deleted={deleted_count}')

            # 刑满释放后入监，恢复档案为在押状态
            if exit_reason == '刑满释放':
                from apps.users.models import PrisonerArchive
                PrisonerArchive.objects.filter(prisoner_no=prisoner_no).update(is_released=False, status='在押')
                logger.info(f"入监恢复档案: prisoner_no={prisoner_no}")
            logger.info(f"Entry record created: id={record.id}, prisoner={prisoner_no}")

            # 异步生成视频（新线程，不阻塞主请求）
            transaction.on_commit(lambda: threading.Thread(
                target=_run_video_generation_async, args=(record.id,)).start())

            return True, '提交成功', {'id': record.id, 'status': record.status}

    @staticmethod
    def create_return_record(
        prisoner_no, prisoner_name, prisoner_photo, prison_area, prison_area_name,
        entry_date, police_face, operator_id, operator_name, entry_status=None, abnormal_reason=None,
        start_time=None, end_time=None, police_name=None
    ):
        """回监记录：与入监类似，但需要处理同一编号回监时的统计回退逻辑"""
        with transaction.atomic():
            # 查找该罪犯的最后一条出监记录，获取出监原因
            exit_record = RecordRepository.get_last_exit_by_prisoner_no(prisoner_no)
            exit_reason = exit_record.reason if exit_record else None

            print(f'[回监DEBUG] prisoner_no={prisoner_no}, prison_area={prison_area}, exit_record={exit_record}, exit_reason={exit_reason}')

            record = RecordRepository.create(
                prisoner_no=prisoner_no,
                prisoner_name=prisoner_name,
                prisoner_photo=prisoner_photo,
                prison_area=prison_area,
                prison_area_name=prison_area_name,
                type='entry',
                entry_date=entry_date,
                police_face=police_face,
                police_name=police_name or operator_name,
                operator_id=operator_id,
                operator_name=operator_name,
                status=entry_status or 'normal',
                abnormal_reason=abnormal_reason or '',
                start_time=start_time,
                end_time=end_time,
                video_url='',
            )

            # 删除今日出监记录（回监 = 撤销出监）
            from apps.users.models import TodayExitRecord
            deleted_count, _ = TodayExitRecord.objects.filter(prisoner_no=prisoner_no).delete()
            print(f'[回监DEBUG] 删除出监记录: prisoner_no={prisoner_no}, deleted={deleted_count}')

            # 刑满释放后回监，恢复档案为在押状态
            if exit_reason == '刑满释放':
                from apps.users.models import PrisonerArchive
                PrisonerArchive.objects.filter(prisoner_no=prisoner_no).update(is_released=False, status='在押')
                logger.info(f"回监恢复档案: prisoner_no={prisoner_no}")
            logger.info(f"Return record created: id={record.id}, prisoner={prisoner_no}, exit_reason={exit_reason}")

            # 异步生成视频（新线程，不阻塞主请求）
            transaction.on_commit(lambda: threading.Thread(
                target=_run_video_generation_async, args=(record.id,)).start())

            return True, '提交成功', {'id': record.id, 'status': record.status}

    @staticmethod
    def list_records(type=None, start_timestamp=None, end_timestamp=None, prison_area=None,
                     prisoner_name=None, prisoner_no=None, reason=None, page=1, page_size=10,
                     request_host=None):
        from django.utils import timezone as tz

        queryset = RecordRepository.filter(
            type=type, start_timestamp=start_timestamp, end_timestamp=end_timestamp, prison_area=prison_area,
            prisoner_name=prisoner_name, prisoner_no=prisoner_no, reason=reason
        )

        total = queryset.count()
        offset = (page - 1) * page_size
        records = list(queryset[offset:offset + page_size])
        missing_exit_photos = {
            record.prisoner_no for record in records
            if record.type == 'exit' and not record.prisoner_photo
        }
        archives = PrisonerArchive.objects.filter(prisoner_no__in=missing_exit_photos)
        archive_portraits = {
            number: select_archive_portrait(media, normalize_archive_photo_url)[0]
            for number, media in archives.values_list('prisoner_no', 'media_info')
        }

        host = request_host or 'localhost:8000'

        data = []
        for record in records:
            def build_url(path):
                if not path:
                    return None
                if path.startswith('http'):
                    return path
                return f"http://{host}{path}"

            # 入监记录需要显示出监原因
            exit_reason = None
            if record.type == 'entry':
                exit_record = RecordRepository.get_last_exit_by_prisoner_no(record.prisoner_no)
                exit_reason = exit_record.reason if exit_record else None

            prisoner_photo = record.prisoner_photo
            if record.type == 'exit' and not prisoner_photo:
                prisoner_photo = archive_portraits.get(record.prisoner_no)

            # 转换为本地时区后再格式化
            exit_date_local = tz.localtime(record.exit_date) if record.exit_date else None
            entry_date_local = tz.localtime(record.entry_date) if record.entry_date else None
            created_at_local = tz.localtime(record.created_at) if record.created_at else None

            data.append({
                'id': record.id,
                'prisoner_no': record.prisoner_no,
                'prisoner_name': record.prisoner_name,
                'prisoner_photo': build_url(prisoner_photo),
                'prison_area_name': record.prison_area_name,
                'type': record.type,
                'reason': record.reason,  # 入监时填写的理由（可为空）
                'exit_reason': exit_reason,  # 出监原因（入监记录特有）
                'exit_date': exit_date_local.strftime('%Y-%m-%d %H:%M') if exit_date_local else None,
                'entry_date': entry_date_local.strftime('%Y-%m-%d %H:%M') if entry_date_local else None,
                'police_face': build_url(record.police_face),
                'police_name': record.police_name,
                'swat_face': build_url(record.swat_face),
                'swat_name': record.swat_name,
                'armed_police_signature': build_url(record.armed_police_signature),
                'armed_police_face': build_url(record.armed_police_face),
                'armed_police_name': record.armed_police_name,
                'hospital_name': record.hospital_name,
                'start_time': record.start_time,
                'end_time': record.end_time,
                'video_url': build_url(record.video_url),
                'attachments': [build_url(a) for a in (record.attachments or [])],
                'status': record.status,
                'created_at': created_at_local.strftime('%Y-%m-%d %H:%M:%S') if created_at_local else '',
            })

        return True, '获取成功', {
            'data': data,
            'num': total,
        }

    @staticmethod
    def get_prison_messages(page=1, page_size=20, prison_area=None):
        """获取今日释放人员列表 - 从档案库查询今天刑满释放的人，用is_released判断状态"""
        from apps.users.models import PrisonerArchive
        from apps.users.dict import get_prison_area_name
        from datetime import date
        import re

        today = date.today()
        today_str = today.strftime('%Y-%m-%d')
        logger.info(f'[今日释放人员] 查询日期: {today_str}, prison_area: {prison_area}')

        # 从档案库查询所有罪犯
        qs = PrisonerArchive.objects.all()
        if prison_area:
            from apps.users.dict import expand_prison_area_values
            qs = qs.filter(prison_area__in=expand_prison_area_values(prison_area))

        # 筛选今天刑满释放的人 - 支持多种日期格式
        archive_records = []
        for r in qs:
            sentence_end = r.sentence_end or ''
            # 处理不同日期格式：2026-08-05, 2026.08.05, 2026/08/05
            match = re.match(r'(\d{4})[-./年](\d{1,2})[-./月](\d{1,2})', sentence_end)
            if match:
                normalized = f"{match.group(1)}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"
                if normalized == today_str:
                    archive_records.append(r)

        logger.info(f'[今日释放人员] 找到 {len(archive_records)} 条记录')

        total = len(archive_records)
        start = (page - 1) * page_size
        end = start + page_size
        page_records = archive_records[start:end]

        data = [{
            'id': r.id,
            'prisoner_no': r.prisoner_no,
            'prisoner_name': r.prisoner_name,
            'prison_area_name': get_prison_area_name(r.prison_area) or r.prison_area or '',
            'reason': '刑满释放',
            'status': '已释放' if r.is_released else '未释放',
        } for r in page_records]

        return True, '获取成功', {'data': data, 'num': total}

    @staticmethod
    def get_record(record_id, request_host=None):
        from django.utils import timezone as tz

        record = RecordRepository.get_by_id(record_id)
        if not record:
            return False, '记录不存在', None

        host = request_host or 'localhost:8000'

        def build_url(path):
            if not path:
                return None
            if path.startswith('http'):
                return path
            return f"http://{host}{path}"

        # 转换为本地时区后再格式化
        exit_date_local = tz.localtime(record.exit_date) if record.exit_date else None
        entry_date_local = tz.localtime(record.entry_date) if record.entry_date else None

        return True, '获取成功', {
            'id': record.id,
            'prisoner_no': record.prisoner_no,
            'prisoner_name': record.prisoner_name,
            'prisoner_photo': build_url(record.prisoner_photo),
            'prison_area': record.prison_area,
            'prison_area_name': record.prison_area_name,
            'type': record.type,
            'reason': record.reason,
            'exit_date': exit_date_local.strftime('%Y-%m-%d %H:%M') if exit_date_local else None,
            'entry_date': entry_date_local.strftime('%Y-%m-%d %H:%M') if entry_date_local else None,
            'police_face': build_url(record.police_face),
            'police_name': record.police_name,
            'swat_face': build_url(record.swat_face),
            'swat_name': record.swat_name,
            'armed_police_signature': build_url(record.armed_police_signature),
            'armed_police_face': build_url(record.armed_police_face),
            'armed_police_name': record.armed_police_name,
            'hospital_type': record.hospital_type,
            'hospital_name': record.hospital_name,
            'start_time': record.start_time,
            'end_time': record.end_time,
            'video_url': build_url(record.video_url),
            'status': record.status,
        }

    @staticmethod
    def export_records(type=None, start_timestamp=None, end_timestamp=None, prison_area=None,
                       prisoner_name=None, prisoner_no=None, reason=None, request_host=None):
        """导出记录为CSV数据"""
        from django.utils import timezone as tz

        queryset = RecordRepository.filter(
            type=type, start_timestamp=start_timestamp, end_timestamp=end_timestamp, prison_area=prison_area,
            prisoner_name=prisoner_name, prisoner_no=prisoner_no, reason=reason
        )

        records = queryset[:5000]  # 限制最多导出5000条

        host = request_host or 'localhost:8000'

        def build_url(path):
            if not path:
                return ''
            if path.startswith('http'):
                return path
            return f"http://{host}{path}"

        data = []
        for record in records:
            # 入监记录需要显示出监原因
            exit_reason = None
            if record.type == 'entry':
                exit_record = RecordRepository.get_last_exit_by_prisoner_no(record.prisoner_no)
                exit_reason = exit_record.reason if exit_record else None

            # 转换为本地时区后再格式化
            exit_date_local = tz.localtime(record.exit_date) if record.exit_date else None
            entry_date_local = tz.localtime(record.entry_date) if record.entry_date else None
            created_at_local = tz.localtime(record.created_at) if record.created_at else None

            data.append({
                'prison_area_name': record.prison_area_name,
                'prisoner_name': record.prisoner_name,
                'prisoner_no': record.prisoner_no,
                'type': '出监' if record.type == 'exit' else '入监',
                'exit_date': exit_date_local.strftime('%Y-%m-%d %H:%M') if exit_date_local else '',
                'entry_date': entry_date_local.strftime('%Y-%m-%d %H:%M') if entry_date_local else '',
                'reason': record.reason or '',
                'exit_reason': exit_reason or '',
                'police_face': build_url(record.police_face),
                'police_name': record.police_name or '',
                'swat_face': build_url(record.swat_face),
                'swat_name': record.swat_name or '',
                'armed_police_signature': build_url(record.armed_police_signature),
                'armed_police_face': build_url(record.armed_police_face),
                'armed_police_name': record.armed_police_name or '',
                'hospital_name': record.hospital_name if record.reason == '外出就医' else '',
                'video': build_url(record.video_url),
                'status': record.status,
                'created_at': created_at_local.strftime('%Y-%m-%d %H:%M:%S') if created_at_local else '',
            })

        return True, '导出成功', data
