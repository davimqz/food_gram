export type User = {
  id: number;
  username: string;
  email: string;
  display_name: string;
  home_neighborhood: string | null;
  created_at: string;
};

export type Restaurant = {
  id: number;
  name: string;
  cuisine: string;
  price_range: number;
  address: string;
  neighborhood: string | null;
  rating_avg: number;
  rating_count: number;
  like_count: number;
  created_at: string;
};

export type FeedItem = {
  review: { id: number; rating: number; text: string | null; created_at: string };
  author: Pick<User, "id" | "username" | "display_name">;
  restaurant: Pick<
    Restaurant,
    | "id"
    | "name"
    | "cuisine"
    | "price_range"
    | "rating_avg"
    | "rating_count"
    | "like_count"
  >;
};

export type ActionState = { error: string | null };

export type RecommendationItem = {
  restaurant: Restaurant;
  total_score: number;
  factors: Record<string, number>;
  contributions: Record<string, number>;
  explanation: string;
};

export type RecommendationResponse = {
  status: "ready" | "pending";
  generated_at: string | null;
  items: RecommendationItem[];
};
