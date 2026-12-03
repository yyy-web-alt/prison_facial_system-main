import {
  DashboardOutlined,
  TeamOutlined,
  SnippetsOutlined,
  CopyOutlined,
  SafetyCertificateOutlined,
  AppstoreOutlined,
  ExclamationCircleOutlined,
} from "@ant-design/icons";

export const canHandleExitExceptions = (username) => ['xfzxk', 'yzk'].includes(username);

export const allMenus = [
  {
    key: "/dashboard",
    icon: <DashboardOutlined />,
    label: "首页",
  },
  {
    key: "/prisoners",
    icon: <TeamOutlined />,
    label: "档案库",
  },
  {
    key: "/statistics",
    icon: <CopyOutlined />,
    label: "出监记录",
  },
  {
    key: "/return-records",
    icon: <SnippetsOutlined />,
    label: "回监记录",
  },
  {
    key: "/exit-exceptions",
    icon: <ExclamationCircleOutlined />,
    label: "异常处理",
  },
  {
    key: "/permission",
    icon: <SafetyCertificateOutlined />,
    label: "账号管理",
  },
  {
    key: "/type-management",
    icon: <AppstoreOutlined />,
    label: "出监原因管理",
  },
];

export const getFirstMenuPath = (username) => {
  if (canHandleExitExceptions(username)) return '/exit-exceptions';
  const firstMenu = allMenus[0];
  return firstMenu ? firstMenu.key : '/dashboard';
};
