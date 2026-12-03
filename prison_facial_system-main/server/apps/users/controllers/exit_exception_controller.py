from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView, exception_handler

from apps.users.config import JWTAuthentication
from apps.users.models import EnforcementFollowUp, ExitEntryRecord


ENFORCEMENT_REASONS = ('假释', '保外就医')
DEPARTMENT_ACCOUNTS = ('xfzxk', 'yzk')


class CanHandleExitExceptions(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        return user.is_authenticated and user.is_active and user.username in DEPARTMENT_ACCOUNTS


def unreturned_exits(username):
    movements = ExitEntryRecord.objects.filter(type__in=('exit', 'entry')).alias(
        movement_at=Coalesce('entry_date', 'exit_date', 'created_at'),
    ).filter(movement_at__lte=timezone.now())
    later_movement = movements.filter(prisoner_no=OuterRef('prisoner_no')).filter(
        Q(movement_at__gt=OuterRef('movement_at'))
        | Q(movement_at=OuterRef('movement_at'), pk__gt=OuterRef('pk'))
    )
    exits = movements.filter(type='exit').exclude(reason__in=('', '刑满释放')).filter(~Exists(later_movement))
    if username == 'xfzxk':
        return exits.filter(reason__in=ENFORCEMENT_REASONS)
    return exits.exclude(reason__in=ENFORCEMENT_REASONS)


class ExceptionListInput(serializers.Serializer):
    state = serializers.ChoiceField(choices=('pending', 'handled'), default='pending')
    page = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=10)


class ExceptionResolutionInput(serializers.Serializer):
    exit_record_id = serializers.IntegerField(min_value=1)
    note = serializers.CharField(max_length=500)


class ExitExceptionController(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [CanHandleExitExceptions]

    def get_exception_handler(self):
        return exception_handler

    def get(self, request):
        query = ExceptionListInput(data=request.query_params)
        query.is_valid(raise_exception=True)
        options = query.validated_data
        records = unreturned_exits(request.user.username).filter(
            enforcement_follow_up__isnull=options['state'] == 'pending',
        ).select_related('enforcement_follow_up').order_by('-movement_at', '-pk')
        paginator = Paginator(records, options['limit'])
        rows = []
        for record in paginator.get_page(options['page']):
            follow_up = getattr(record, 'enforcement_follow_up', None)
            rows.append({
                'id': record.pk,
                'prisoner_no': record.prisoner_no,
                'prisoner_name': record.prisoner_name,
                'prison_area_name': record.prison_area_name,
                'reason': record.reason,
                'exit_date': timezone.localtime(record.exit_date or record.created_at).strftime('%Y-%m-%d %H:%M'),
                'note': follow_up.note if follow_up else '',
                'operator_username': follow_up.operator_username if follow_up else '',
                'handled_at': timezone.localtime(follow_up.updated_at).strftime('%Y-%m-%d %H:%M') if follow_up else '',
            })
        response = Response({'code': 1, 'data': rows, 'num': paginator.count})
        response['Cache-Control'] = 'no-store'
        return response

    @transaction.atomic
    def post(self, request):
        submitted = ExceptionResolutionInput(data=request.data)
        submitted.is_valid(raise_exception=True)
        values = submitted.validated_data
        record = unreturned_exits(request.user.username).select_for_update().filter(
            pk=values['exit_record_id'],
        ).first()
        if record is None:
            return Response({'code': 0, 'msg': '该记录不在当前账号的处理名单中，请刷新列表'},
                            status=status.HTTP_409_CONFLICT)
        _, created = EnforcementFollowUp.objects.get_or_create(
            exit_record=record,
            defaults={'note': values['note'], 'operator_username': request.user.username},
        )
        if not created:
            return Response({'code': 0, 'msg': '该记录已处理，请刷新列表'},
                            status=status.HTTP_409_CONFLICT)
        return Response({'code': 1, 'msg': '处理结果已保存'})
