import React, { useEffect, useState } from "react";
import { api } from "../api";
import { setTracking } from "../audio";
import { Frame, useMe, useRoute } from "../App";
import { Dashboard, Lessons } from "./Home";
import { LessonPage } from "./Lesson";
import { MyRecordings, MyFeedback, MyReport, Settings } from "./Mine";
import { VideoReview } from "./Video";
import { MicCheck } from "./MicCheck";

export function StudentApp() {
  setTracking(true);
  const route = useRoute();
  const { me } = useMe();
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    const f = () => api.get("/api/my/feedback/unread").then((r) => setUnread(r.unread)).catch(() => {});
    f();
    const t = setInterval(f, 60000);
    return () => clearInterval(t);
  }, [route.join("/")]);
  if (!me || me.kind !== "student") return null;
  const nav = [
    { path: "", label: "Home", icon: "home" },
    { path: "lessons", label: "Lessons", icon: "book" },
    { path: "recordings", label: "My recordings", icon: "headphones" },
    { path: "feedback", label: "Feedback", icon: "chat", badge: unread },
    { path: "report", label: "My report", icon: "chart" },
    { path: "settings", label: "Voice and help", icon: "gear" },
    { path: "mic", label: "Microphone check", icon: "mic" },
  ];
  const [a, b] = route;
  let page: React.ReactNode;
  if (a === "lessons" && b) page = <LessonPage id={Number(b)} key={b} />;
  else if (a === "video" && b) page = <VideoReview lessonId={Number(b)} />;
  else if (a === "lessons") page = <Lessons />;
  else if (a === "recordings") page = <MyRecordings />;
  else if (a === "feedback") page = <MyFeedback onRead={() => api.get("/api/my/feedback/unread").then((r) => setUnread(r.unread))} />;
  else if (a === "report") page = <MyReport />;
  else if (a === "settings") page = <Settings />;
  else if (a === "mic") page = <MicCheck />;
  else page = <Dashboard unread={unread} />;
  return (
    <Frame nav={nav} route={route} who={`${me.full_name}, ${me.student_id}`}>
      {page}
    </Frame>
  );
}
