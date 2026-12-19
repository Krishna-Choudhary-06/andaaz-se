import Link from "next/link";
import TopNav from "../components/TopNav";

export default function HomePage() {
  return (
    <>
      <TopNav />
      <main className="container">
        <section className="hero-center">
          <span className="eyebrow-badge">Zero-Hallucination Multimodal Extraction</span>
          <h1 className="hero-title">
            Turn Dadi&apos;s kitchen commentary into a recipe anyone can follow.
          </h1>
          <p className="hero-sub">
            Cultural expressions like <span className="highlight-turmeric">&ldquo;thoda sa&rdquo;</span> and{" "}
            <span className="highlight-turmeric">&ldquo;jab color badal jaye&rdquo;</span> are preserved
            verbatim—never hallucinated into fake grams.
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "12px", justifyContent: "center" }}>
            <Link className="btn btn-primary" href="/upload">
              Upload a cooking video &rarr;
            </Link>
            <Link className="btn btn-secondary" href="/jobs">
              Live Pipeline &amp; Jobs
            </Link>
            <Link className="btn btn-secondary" href="/recipes/R001">
              Open Recipe Studio (R001)
            </Link>
          </div>
        </section>

        <section aria-labelledby="how-it-works-heading" style={{ display: "grid", gap: "16px" }}>
          <div className="section-header">
            <h2 id="how-it-works-heading">How Multimodal Extraction Works</h2>
            <span className="mono" style={{ color: "var(--outline)", fontSize: "0.82rem" }}>
              AWS Step Functions &middot; Parallel Execution
            </span>
          </div>

          <div className="three-col-grid">
            <article className="stage-card">
              <span className="mono" style={{ color: "var(--saffron)", fontSize: "0.78rem" }}>
                01 &middot; PARALLEL
              </span>
              <h3>1. Audio + Amazon Transcribe</h3>
              <p>
                Extracts 16kHz mono WAV and transcribes Hindi &amp; Hinglish commentary with exact
                timestamps.
              </p>
            </article>
            <article className="stage-card">
              <span className="mono" style={{ color: "var(--turmeric)", fontSize: "0.78rem" }}>
                02 &middot; PARALLEL
              </span>
              <h3>2. 5s Frame Vision (Bedrock)</h3>
              <p>
                Samples crisp video frames every 5 seconds in cost-saving batches to verify browning,
                pours, and visual state.
              </p>
            </article>
            <article className="stage-card">
              <span className="mono" style={{ color: "var(--emerald)", fontSize: "0.78rem" }}>
                03 &middot; VALIDATED
              </span>
              <h3>3. Strands AI Agent + Pydantic</h3>
              <p>
                Fuses speech + visual cues into a strictly validated recipe and flags uncertain
                phrases instead of guessing.
              </p>
            </article>
          </div>
        </section>
      </main>
    </>
  );
}
