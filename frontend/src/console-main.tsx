import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import Console from "./Console";
import "./fonts";
import { useLive } from "./hooks/useLive";
import "./styles.css";

/** Component wrapper that provides live state to the console */
function ConsoleApp() {
  const live = useLive();
  return <Console live={live} />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter basename="/console" future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ConsoleApp />
    </BrowserRouter>
  </React.StrictMode>,
);
