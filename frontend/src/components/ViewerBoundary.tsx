import { Component, type ReactNode } from "react";

/** A missing WebGL context or a failed chunk must never blank the console. */
export default class ViewerBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed
      ? <p className="muted" role="status">The 3D view is not available in this browser. The sensor buttons below show the same states.</p>
      : this.props.children;
  }
}
