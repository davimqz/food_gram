"use client";

export default function ErrorPage({
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <section className="page narrow">
      <h1>Não foi possível carregar esta página</h1>
      <p>Confira se o backend está disponível e tente novamente.</p>
      <button onClick={reset}>Tentar novamente</button>
    </section>
  );
}
