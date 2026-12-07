import React from "react";
import ReactDOM from "react-dom/client";
import { App } from "./App";
import { PreferencesProvider } from "./features/settings/preferences";
import { AuthProvider } from "./features/auth/AuthProvider";
import { FeatureNoticeProvider } from "./shared/FeatureNotice";
import "./styles.css";
ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <PreferencesProvider>
      <AuthProvider>
        <FeatureNoticeProvider>
          <App />
        </FeatureNoticeProvider>
      </AuthProvider>
    </PreferencesProvider>
  </React.StrictMode>,
);
