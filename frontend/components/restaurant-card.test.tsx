import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RestaurantCard } from "@/components/restaurant-card";

describe("RestaurantCard", () => {
  it("shows the restaurant metrics and link", () => {
    render(
      <RestaurantCard
        restaurant={{
          id: 7,
          name: "Cantina",
          cuisine: "italiana",
          price_range: 2,
    address: "Rua A",
    neighborhood: null,
          rating_avg: 4.5,
          rating_count: 8,
          like_count: 3,
          created_at: "2026-09-03T10:00:00Z",
        }}
      />,
    );
    expect(screen.getByRole("link", { name: "Cantina" })).toHaveAttribute(
      "href",
      "/restaurants/7",
    );
    expect(screen.getByText("4.5")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
  });
});
