import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { AuthProvider } from "./features/auth/AuthProvider";
import { FeatureNoticeProvider } from "./shared/FeatureNotice";
import "./styles.css";
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <AuthProvider>
      <FeatureNoticeProvider>
        <App />
      </FeatureNoticeProvider>
    </AuthProvider>
  </React.StrictMode>,
);
