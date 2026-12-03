import React from 'react';
import Login from '@/pages/login';
import MainLayout from '@/layouts/MainLayout';
import Dashboard from '@/pages/dashboard';
import PrisonerList from '@/pages/prisoners/list';
import PrisonerDetail from '@/pages/prisoners/detail';
import Statistics from '@/pages/statistics';
import ReturnRecords from '@/pages/return-records';
import ExitExceptions from '@/pages/exit-exceptions';
import Permission from '@/pages/permission';
import TypeManagement from '@/pages/type-management';

const routes = [
  { path: '/login', element: <Login /> },
  {
    path: '/',
    element: <MainLayout />,
    children: [
      { path: '/dashboard', element: <Dashboard /> },
      { path: '/prisoners', element: <PrisonerList /> },
      { path: '/prisoners/:id', element: <PrisonerDetail /> },
      { path: '/statistics', element: <Statistics /> },
      { path: '/return-records', element: <ReturnRecords /> },
      { path: '/exit-exceptions', element: <ExitExceptions /> },
      { path: '/permission', element: <Permission /> },
      { path: '/type-management', element: <TypeManagement /> },
    ],
  },
  { path: '*', element: <div>404 Not Found</div> }
];

export default routes;
