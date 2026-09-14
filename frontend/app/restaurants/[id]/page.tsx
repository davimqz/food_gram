import { notFound, redirect } from "next/navigation";

import { likeAction, reviewAction } from "@/app/actions";
import { ReviewForm } from "@/components/action-form";
import { api, ApiError } from "@/lib/api";
import { getDemoUserId } from "@/lib/session";

export default async function RestaurantPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  if (!(await getDemoUserId())) redirect("/login");
  const id = Number((await params).id);
  if (!Number.isInteger(id) || id < 1) notFound();

  let restaurant;
  try {
    restaurant = await api.getRestaurant(id);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    throw error;
  }
  return (
    <section className="page narrow">
      <p className="eyebrow">
        {restaurant.cuisine} · {"$".repeat(restaurant.price_range)}
      </p>
      <h1>{restaurant.name}</h1>
      <p>{restaurant.address}</p>
      <dl className="metrics large">
        <div><dt>Nota</dt><dd>{restaurant.rating_avg.toFixed(1)}</dd></div>
        <div><dt>Avaliações</dt><dd>{restaurant.rating_count}</dd></div>
        <div><dt>Likes</dt><dd>{restaurant.like_count}</dd></div>
      </dl>
      <form action={likeAction.bind(null, id)}>
        <button>Curtir restaurante</button>
      </form>
      <section className="panel">
        <h2>Registrar visita</h2>
        <ReviewForm action={reviewAction.bind(null, id)} />
      </section>
    </section>
  );
}
