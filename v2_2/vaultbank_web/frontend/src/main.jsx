import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.jsx";
import { workspaceIdentity } from "./utils/workspaceIdentity";

const root = createRoot(document.getElementById("root"));
try {
  // An explicit workspace link must override any previous tab/origin pin
  // synchronously, before the first dashboard request.
  workspaceIdentity();
  root.render(<StrictMode><App /></StrictMode>);
} catch {
  root.render(<p role="alert">Invalid workspace link. Open a valid workspace URL.</p>);
}
