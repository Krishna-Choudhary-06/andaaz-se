import Link from "next/link";

export default function HomePage() {
  return (
    <main className="shell">
      <section className="hero">
        <p className="eyebrow">ANDAAZ SE</p>
        <h1>Recipes, the way you make them.</h1>
        <p className="intro">
          Start with a cooking video. We’ll turn it into a recipe you can come
          back to.
        </p>
        <Link className="button button-link" href="/upload">
          Upload a video
        </Link>
      </section>
    </main>
  );
}
