import { redirect } from "next/navigation";

import { RestaurantCard } from "@/components/restaurant-card";
import { api } from "@/lib/api";
import { getDemoUserId } from "@/lib/session";

export default async function RecommendationsPage() {
  const userId = await getDemoUserId();
  if (!userId) redirect("/login");
  const recommendations = await api.getRecommendations(userId);

  return (
    <section className="page">
      <p className="eyebrow">Ranking explicável</p>
      <h1>Recomendações</h1>
      {recommendations.status === "pending" ? (
        <p className="empty">
          O worker ainda está calculando suas recomendações. Atualize esta página em
          alguns instantes.
        </p>
      ) : recommendations.items.length === 0 ? (
        <p className="empty">
          Não há novos restaurantes para recomendar. Restaurantes já avaliados ficam
          fora do ranking.
        </p>
      ) : (
        <div className="grid">
          {recommendations.items.map((item) => (
            <div className="recommendation" key={item.restaurant.id}>
              <RestaurantCard restaurant={item.restaurant} />
              <p>
                <strong>Score {(item.total_score * 100).toFixed(1)}%</strong>
                <br />
                {item.explanation}
              </p>
            </div>
          ))}
        </div>
      )}
      {recommendations.generated_at ? (
        <p>
          <time dateTime={recommendations.generated_at}>
            Gerado em {new Date(recommendations.generated_at).toLocaleString("pt-BR")}
          </time>
        </p>
      ) : null}
    </section>
  );
}
