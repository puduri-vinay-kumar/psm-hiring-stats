import { Component, type ReactNode } from "react";
import { Button, Note } from "./ui";

/** Keeps the menu usable when one page fails, instead of a blank screen. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="space-y-3">
        <Note tone="bad">This page could not be shown. Reload it, or open another page from the menu.</Note>
        <Button onClick={() => window.location.reload()}>Reload</Button>
      </div>
    );
  }
}
