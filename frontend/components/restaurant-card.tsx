import Link from "next/link";

import type { Restaurant } from "@/lib/types";

export function RestaurantCard({ restaurant }: { restaurant: Restaurant }) {
  return (
    <article className="card">
      <div>
        <p className="eyebrow">
          {restaurant.cuisine} · {"$".repeat(restaurant.price_range)}
        </p>
        <h2>
          <Link href={`/restaurants/${restaurant.id}`}>{restaurant.name}</Link>
        </h2>
        <p>{restaurant.address}</p>
      </div>
      <dl className="metrics">
        <div><dt>Nota</dt><dd>{restaurant.rating_avg.toFixed(1)}</dd></div>
        <div><dt>Avaliações</dt><dd>{restaurant.rating_count}</dd></div>
        <div><dt>Likes</dt><dd>{restaurant.like_count}</dd></div>
      </dl>
    </article>
  );
}
