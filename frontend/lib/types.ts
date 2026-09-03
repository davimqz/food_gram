export type User = {
  id: number;
  username: string;
  email: string;
  display_name: string;
  created_at: string;
};

export type Restaurant = {
  id: number;
  name: string;
  cuisine: string;
  price_range: number;
  address: string;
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
