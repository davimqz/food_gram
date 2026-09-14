import { redirect } from "next/navigation";

import { RestaurantCard } from "@/components/restaurant-card";
import { api } from "@/lib/api";
import { getDemoUserId } from "@/lib/session";

export default async function RestaurantsPage() {
  if (!(await getDemoUserId())) redirect("/login");
  const restaurants = await api.listRestaurants();
  return (
    <section className="page">
      <p className="eyebrow">Descobrir</p>
      <h1>Restaurantes</h1>
      {restaurants.length === 0 ? (
        <p className="empty">Nenhum restaurante cadastrado ainda.</p>
      ) : (
        <div className="grid">
          {restaurants.map((item) => <RestaurantCard key={item.id} restaurant={item} />)}
        </div>
      )}
    </section>
  );
}
