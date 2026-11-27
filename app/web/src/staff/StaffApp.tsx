import React, { useEffect, useState } from "react";
import { api } from "../api";
import { setTracking } from "../audio";
import { Frame, useMe, useRoute } from "../App";
import { StaffHome } from "./Home";
import { Students, StudentDetail } from "./Students";
import { ReviewList, ReviewDetail, VideoReviews } from "./Review";
import { LessonList } from "./Lessons";
import { Editor } from "./Editor";
import { Reports } from "./Reports";
import { Backup } from "./Backup";
import { Teachers, SettingsPage, HelpTexts, Storage, Terms, Restore } from "./Admin";
import { LessonPage } from "../student/Lesson";

export function StaffApp() {
  setTracking(false);
  const route = useRoute();
  const { me } = useMe();
  const [dash, setDash] = useState<any>(null);
  useEffect(() => {
    api.get("/api/staff/dashboard").then(setDash).catch(() => {});
  }, [route.join("/")]);
  if (!me || me.kind !== "staff") return null;
  const admin = me.role === "admin";
  const nav = [
    { path: "", label: "Home", icon: "home" },
    { path: "students", label: "Students", icon: "users" },
    { path: "review", label: "Recordings to review", icon: "headphones", badge: dash?.new_replies || 0 },
    { path: "videos", label: "Video reviews", icon: "video", badge: dash?.video_reviews_waiting || 0 },
    { path: "lessons", label: "Lessons", icon: "book" },
    { path: "reports", label: "Reports", icon: "chart" },
    { path: "backup", label: "Backup", icon: "save" },
    ...(admin
      ? [
          { path: "teachers", label: "Teachers", icon: "key", group: "Admin" },
          { path: "settings", label: "Settings", icon: "gear", group: "Admin" },
          { path: "help", label: "Help text", icon: "globe", group: "Admin" },
          { path: "storage", label: "Storage and archive", icon: "disk", group: "Admin" },
          { path: "terms", label: "Voices and words", icon: "speaker", group: "Admin" },
          { path: "restore", label: "Restore and log", icon: "restore", group: "Admin" },
        ]
      : []),
  ];
  const [a, b, c] = route;
  let page: React.ReactNode;
  if (a === "students" && b) page = <StudentDetail id={Number(b)} />;
  else if (a === "students") page = <Students />;
  else if (a === "review" && b && b.startsWith("student-")) page = <ReviewList studentId={Number(b.slice(8))} key={b} />;
  else if (a === "review" && b) page = <ReviewDetail id={Number(b)} key={b} />;
  else if (a === "review") page = <ReviewList />;
  else if (a === "videos") page = <VideoReviews />;
  else if (a === "lessons" && b === "new") page = <Editor key="new" />;
  else if (a === "lessons" && b && c === "preview") page = <LessonPage id={Number(b)} preview />;
  else if (a === "lessons" && b) page = <Editor id={Number(b)} key={b} />;
  else if (a === "lessons") page = <LessonList />;
  else if (a === "reports") page = <Reports tab={b} key={b || "all"} />;
  else if (a === "backup") page = <Backup />;
  else if (admin && a === "teachers") page = <Teachers />;
  else if (admin && a === "settings") page = <SettingsPage />;
  else if (admin && a === "help") page = <HelpTexts />;
  else if (admin && a === "storage") page = <Storage />;
  else if (admin && a === "terms") page = <Terms />;
  else if (admin && a === "restore") page = <Restore />;
  else page = <StaffHome dash={dash} />;
  return (
    <Frame nav={nav} route={route} who={`${me.display_name} (${me.role})`}>
      {page}
    </Frame>
  );
}
