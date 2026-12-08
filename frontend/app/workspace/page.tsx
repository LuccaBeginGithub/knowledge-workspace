import { Copilot } from "../../components/copilot";

export default function Workspace() {
  return (
    <main className="workspace" aria-label="Workspace">
      <section className="pane sources" aria-labelledby="sources-title">
        <header className="pane-header"><h1 id="sources-title">Sources</h1></header>
        <div className="source-empty">
          <p className="empty-title">No sources yet</p>
          <p>Added sources will appear here.</p>
        </div>
      </section>

      <section className="pane viewer" aria-labelledby="viewer-title">
        <header className="pane-header"><h2 id="viewer-title">Viewer</h2></header>
        <div className="viewer-empty">
          <svg viewBox="0 0 32 32" width="32" height="32" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
            <path d="M8 4h11l5 5v19H8zM19 4v6h5M12 16h8m-8 5h8" strokeLinejoin="round" strokeLinecap="round" />
          </svg>
          <p className="empty-title">No source selected</p>
          <p>Select a source to open it here.</p>
        </div>
      </section>

      <section className="pane copilot" aria-labelledby="copilot-title">
        <header className="pane-header"><h2 id="copilot-title">Copilot</h2></header>
        <Copilot />
      </section>
    </main>
  );
}
