import Link from "next/link";

export default function NotFound() {
  return (
    <section className="page narrow">
      <h1>Não encontrado</h1>
      <p>Esse conteúdo não existe.</p>
      <Link href="/restaurants">Voltar aos restaurantes</Link>
    </section>
  );
}
