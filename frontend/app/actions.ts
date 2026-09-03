"use server";

import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";

import { api, ApiError } from "@/lib/api";
import { clearDemoUserId, getDemoUserId, setDemoUserId } from "@/lib/session";
import type { ActionState } from "@/lib/types";

const requiredText = (formData: FormData, key: string) =>
  String(formData.get(key) ?? "").trim();

async function currentUserOrLogin(): Promise<number> {
  const userId = await getDemoUserId();
  if (!userId) redirect("/login");
  return userId;
}

const actionError = (error: unknown): ActionState => ({
  error:
    error instanceof ApiError
      ? error.message
      : "Erro inesperado. Tente novamente.",
});

export async function loginAction(
  _state: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const username = requiredText(formData, "username");
  if (!username) return { error: "Informe o username." };
  try {
    const user = await api.getUserByUsername(username);
    await setDemoUserId(user.id);
  } catch (error) {
    return actionError(error);
  }
  redirect("/restaurants");
}

export async function signupAction(
  _state: ActionState,
  formData: FormData,
): Promise<ActionState> {
  try {
    const user = await api.createUser({
      username: requiredText(formData, "username"),
      email: requiredText(formData, "email"),
      display_name: requiredText(formData, "display_name"),
      home_neighborhood: requiredText(formData, "home_neighborhood") || null,
    });
    await setDemoUserId(user.id);
  } catch (error) {
    return actionError(error);
  }
  redirect("/restaurants");
}

export async function logoutAction(): Promise<void> {
  await clearDemoUserId();
  redirect("/login");
}

export async function reviewAction(
  restaurantId: number,
  _state: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const userId = await currentUserOrLogin();
  const rating = Number(formData.get("rating"));
  if (!Number.isInteger(rating) || rating < 1 || rating > 5) {
    return { error: "A nota deve estar entre 1 e 5." };
  }
  try {
    const text = requiredText(formData, "text");
    await api.reviewRestaurant({
      user_id: userId,
      restaurant_id: restaurantId,
      rating,
      text: text || null,
    });
  } catch (error) {
    return actionError(error);
  }
  revalidatePath(`/restaurants/${restaurantId}`);
  revalidatePath("/feed");
  revalidatePath("/recommendations");
  return { error: null };
}

export async function likeAction(restaurantId: number): Promise<void> {
  const userId = await currentUserOrLogin();
  await api.likeRestaurant(restaurantId, userId);
  revalidatePath("/restaurants");
  revalidatePath(`/restaurants/${restaurantId}`);
  revalidatePath("/feed");
}

export async function followAction(
  _state: ActionState,
  formData: FormData,
): Promise<ActionState> {
  const userId = await currentUserOrLogin();
  const username = requiredText(formData, "username");
  if (!username) return { error: "Informe o username." };
  try {
    const followee = await api.getUserByUsername(username);
    await api.follow(userId, followee.id);
  } catch (error) {
    return actionError(error);
  }
  revalidatePath("/feed");
  return { error: null };
}
