import type {
  FeedItem,
  RecommendationResponse,
  Restaurant,
  User,
} from "@/lib/types";

const backendUrl = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${backendUrl}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Accept: "application/json",
      ...(init?.body ? { "Content-Type": "application/json" } : {}),
      ...init?.headers,
    },
  });

  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new ApiError(
      body?.detail ?? "Nao foi possivel concluir a operacao.",
      response.status,
    );
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  getUserByUsername: (username: string) =>
    apiRequest<User>(`/users/by-username/${encodeURIComponent(username)}`),
  createUser: (payload: {
    username: string;
    email: string;
    display_name: string;
    home_neighborhood: string | null;
  }) =>
    apiRequest<User>("/users", { method: "POST", body: JSON.stringify(payload) }),
  listRestaurants: () => apiRequest<Restaurant[]>("/restaurants"),
  getRestaurant: (id: number) => apiRequest<Restaurant>(`/restaurants/${id}`),
  reviewRestaurant: (payload: {
    user_id: number;
    restaurant_id: number;
    rating: number;
    text: string | null;
  }) => apiRequest("/reviews", { method: "POST", body: JSON.stringify(payload) }),
  likeRestaurant: (restaurantId: number, userId: number) =>
    apiRequest(`/restaurants/${restaurantId}/like`, {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    }),
  follow: (followerId: number, followeeId: number) =>
    apiRequest("/follow", {
      method: "POST",
      body: JSON.stringify({ follower_id: followerId, followee_id: followeeId }),
    }),
  getFeed: (userId: number) => apiRequest<FeedItem[]>(`/users/${userId}/feed`),
  getRecommendations: (userId: number) =>
    apiRequest<RecommendationResponse>(`/recommendations?user_id=${userId}`),
};
