import React, { useState } from 'react';
import { Button, Input, Modal, Radio, Result, Space, message } from 'antd';
import TableLayout from '@/components/table-layout';
import useQueryTable from '@/hooks/useQueryTable';
import { canHandleExitExceptions } from '@/router/menus';
import http from '@/server/axios';
import cache from '@/utils/cache';

const endpoint = '/user_manage/record/exit-exceptions';

const recordColumns = [
  { title: '监区', dataIndex: 'prison_area_name', width: 110 },
  { title: '罪犯姓名', dataIndex: 'prisoner_name', width: 120 },
  { title: '罪犯编号', dataIndex: 'prisoner_no', width: 140 },
  { title: '出监时间', dataIndex: 'exit_date', width: 170 },
  { title: '出监原因', dataIndex: 'reason', width: 150 },
];

const ExitExceptionTable = () => {
  const [state, setState] = useState('pending');
  const [selected, setSelected] = useState(null);
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const { tableProps, loading, pagination, run, refresh } = useQueryTable({
    url: endpoint,
    defaultParams: { state: 'pending' },
  });

  const changeState = (nextState) => {
    setState(nextState);
    run({ current: 1, pageSize: pagination.pageSize }, { state: nextState });
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const response = await http.post(endpoint, { exit_record_id: selected.id, note: note.trim() });
      message.success(response.msg);
      setSelected(null);
      run({ current: 1, pageSize: pagination.pageSize }, { state });
    } catch (error) {
      if (error.response?.status === 409) {
        setSelected(null);
        refresh();
      }
    } finally {
      setSaving(false);
    }
  };

  const columns = state === 'pending' ? [
    ...recordColumns,
    {
      title: '操作', key: 'action', width: 110,
      render: (_, record) => (
        <Button type="link" onClick={() => { setNote(''); setSelected(record); }}>处理</Button>
      ),
    },
  ] : [
    ...recordColumns,
    { title: '处理说明', dataIndex: 'note', width: 260, ellipsis: true },
    { title: '处理账号', dataIndex: 'operator_username', width: 120 },
    { title: '处理时间', dataIndex: 'handled_at', width: 170 },
  ];

  return (
    <>
      <TableLayout
        loading={loading}
        tableProps={tableProps}
        columns={columns}
        headerLayout={
          <Space style={{ marginBottom: 10 }}>
            <Radio.Group value={state} onChange={event => changeState(event.target.value)}>
              <Radio.Button value="pending">待处理</Radio.Button>
              <Radio.Button value="handled">已处理</Radio.Button>
            </Radio.Group>
            <Button onClick={refresh}>刷新</Button>
          </Space>
        }
      />
      <Modal
        title="异常处理"
        open={Boolean(selected)}
        onCancel={() => setSelected(null)}
        onOk={handleSave}
        okText="保存处理结果"
        cancelText="取消"
        confirmLoading={saving}
        okButtonProps={{ disabled: !note.trim() }}
        cancelButtonProps={{ disabled: saving }}
        closable={!saving}
        maskClosable={!saving}
        keyboard={!saving}
      >
        {selected && <p>{selected.prisoner_name}（{selected.prisoner_no}） · {selected.reason}</p>}
        <label htmlFor="exit-exception-note">处理说明</label>
        <Input.TextArea
          id="exit-exception-note"
          value={note}
          onChange={event => setNote(event.target.value)}
          rows={4}
          maxLength={500}
          showCount
        />
      </Modal>
    </>
  );
};

const ExitExceptions = () => canHandleExitExceptions(cache.getVal('username'))
  ? <ExitExceptionTable />
  : <Result status="403" title="无异常处理权限" />;

export default ExitExceptions;
