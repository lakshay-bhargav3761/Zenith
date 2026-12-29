import { Component, type ReactNode } from "react";
import { LoadError } from "./ui/misc";

/** Keeps a problem on one page to that page: the sidebar stays, and opening another tab (a new `resetKey`) recovers. */
export class PageBoundary extends Component<{ resetKey: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidUpdate(prev: { resetKey: string }) {
    if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }
  render() {
    if (!this.state.failed) return this.props.children;
    return <LoadError what="This page" error={new Error("Something went wrong while showing it. Your saved data is safe.")} onRetry={() => this.setState({ failed: false })} />;
  }
}
