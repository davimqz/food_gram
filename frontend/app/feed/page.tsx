import Link from "next/link";
import { redirect } from "next/navigation";

import { followAction } from "@/app/actions";
import { FollowForm } from "@/components/action-form";
import { api } from "@/lib/api";
import { getDemoUserId } from "@/lib/session";

export default async function FeedPage() {
  const userId = await getDemoUserId();
  if (!userId) redirect("/login");
  const feed = await api.getFeed(userId);
  return (
    <section className="page">
      <p className="eyebrow">Atividade</p>
      <h1>Seu feed</h1>
      <FollowForm action={followAction} />
      {feed.length === 0 ? (
        <p className="empty">Avalie um restaurante ou siga alguém para preencher o feed.</p>
      ) : (
        <div className="feed">
          {feed.map((item) => (
            <article className="card" key={item.review.id}>
              <p><strong>{item.author.display_name}</strong> avaliou</p>
              <h2>
                <Link href={`/restaurants/${item.restaurant.id}`}>
                  {item.restaurant.name}
                </Link>
              </h2>
              <p className="rating" aria-label={`Nota ${item.review.rating} de 5`}>
                {"★".repeat(item.review.rating)}{"☆".repeat(5 - item.review.rating)}
              </p>
              {item.review.text && <p>{item.review.text}</p>}
              <time dateTime={item.review.created_at}>
                {new Date(item.review.created_at).toLocaleString("pt-BR")}
              </time>
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
