import { Link } from "react-router";

export function NotFoundPage() {
  return (
    <section className="section page">
      <p className="kicker left">404</p>
      <h1 className="display">No page here.</h1>
      <div className="page-actions">
        <Link className="btn-ink" to="/">
          Go home
        </Link>
      </div>
    </section>
  );
}
