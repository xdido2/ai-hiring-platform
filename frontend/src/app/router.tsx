import { createBrowserRouter, Navigate, Outlet, type RouteObject } from "react-router";
import { RouteError } from "./RouteError";
import { StaffLayout } from "./StaffLayout";

// Route groups are lazy chunks: the candidate never downloads recruiter
// screens, and the interview room's audio code loads only in the room.
const page = <T extends Record<string, unknown>>(load: () => Promise<T>, name: keyof T) => async () => ({
  Component: (await load())[name] as React.ComponentType,
});

const devRoutes: RouteObject[] = import.meta.env.DEV
  ? [
      { path: "/dev", lazy: page(() => import("@/features/dev/Workbench"), "Workbench") },
      { path: "/dev/avatar", lazy: page(() => import("@/features/dev/AvatarLab"), "AvatarLab") },
    ]
  : [];

export const router = createBrowserRouter([
  {
    // Root: gives lazy first loads a calm blank instead of a flash of nothing.
    element: <Outlet />,
    hydrateFallbackElement: <div className="min-h-dvh bg-bg" />,
    children: [
  ...devRoutes,
  { path: "/", element: <Navigate to="/jobs" replace /> },
  { path: "/login", lazy: page(() => import("@/features/auth/LoginPage"), "LoginPage"), errorElement: <RouteError /> },

  // Staff
  {
    element: <StaffLayout />,
    errorElement: <RouteError />,
    children: [
      { path: "/jobs", lazy: page(() => import("@/features/jobs/JobsPage"), "JobsPage") },
      { path: "/jobs/new", lazy: page(() => import("@/features/jobs/JobCreatePage"), "JobCreatePage") },
      {
        path: "/jobs/:jobId",
        lazy: page(() => import("@/features/jobs/JobLayout"), "JobLayout"),
        children: [
          { index: true, element: <Navigate to="candidates" replace /> },
          { path: "overview", lazy: page(() => import("@/features/jobs/JobOverview"), "JobOverview") },
          { path: "rubric", lazy: page(() => import("@/features/rubrics/RubricTab"), "RubricTab") },
          { path: "documents", lazy: page(() => import("@/features/documents/DocumentsTab"), "DocumentsTab") },
          { path: "candidates", lazy: page(() => import("@/features/candidates/CandidatesTab"), "CandidatesTab") },
        ],
      },
      { path: "/applications/:applicationId", lazy: page(() => import("@/features/candidates/ApplicationPage"), "ApplicationPage") },
      { path: "/assistant", lazy: page(() => import("@/features/assistant/AssistantPage"), "AssistantPage") },
      { path: "/assistant/:conversationId", lazy: page(() => import("@/features/assistant/AssistantPage"), "AssistantPage") },
    ],
  },

  // Candidate
  { path: "/apply/:jobId", lazy: page(() => import("@/features/candidate/ApplyPage"), "ApplyPage"), errorElement: <RouteError /> },
  { path: "/interview/:token", lazy: page(() => import("@/features/candidate/InviteCapture"), "InviteCapture"), errorElement: <RouteError /> },
  { path: "/interview", lazy: page(() => import("@/features/candidate/InterviewFlow"), "InterviewFlow"), errorElement: <RouteError /> },
  { path: "/status", lazy: page(() => import("@/features/candidate/StatusPage"), "StatusPage"), errorElement: <RouteError /> },

  { path: "*", element: <RouteError /> },
    ],
  },
]);
