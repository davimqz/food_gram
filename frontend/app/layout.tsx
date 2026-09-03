import type { Metadata } from "next";
import Link from "next/link";

import { logoutAction } from "@/app/actions";
import { getDemoUserId } from "@/lib/session";

import "./globals.css";

export const metadata: Metadata = {
  title: "food_gram",
  description: "Diário social e recomendações de restaurantes",
};

export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const userId = await getDemoUserId();
  return (
    <html lang="pt-BR">
      <body>
        <header className="site-header">
          <Link className="brand" href={userId ? "/restaurants" : "/login"}>
            food_gram
          </Link>
          {userId ? (
            <nav aria-label="Navegação principal">
              <Link href="/restaurants">Restaurantes</Link>
              <Link href="/feed">Feed</Link>
              <Link href="/recommendations">Recomendações</Link>
              <form action={logoutAction}>
                <button className="link-button">Sair</button>
              </form>
            </nav>
          ) : null}
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
