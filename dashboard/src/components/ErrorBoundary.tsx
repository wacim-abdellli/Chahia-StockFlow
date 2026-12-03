import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends Component<Props, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || "Erreur inattendue" };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Dashboard ErrorBoundary caught:", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="login-wrap">
          <div className="card login-card">
            <h2 style={{ marginTop: 0 }}>Une erreur d&apos;affichage est survenue</h2>
            <p style={{ color: "var(--muted)" }}>{this.state.message}</p>
            <button
              className="btn btn-primary"
              onClick={() => window.location.reload()}
            >
              Recharger le tableau de bord
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
