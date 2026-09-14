import { cookies } from "next/headers";

const DEMO_USER_COOKIE = "foodgram_demo_user";

export async function getDemoUserId(): Promise<number | null> {
  const value = (await cookies()).get(DEMO_USER_COOKIE)?.value;
  if (!value) return null;
  const id = Number(value);
  return Number.isInteger(id) && id > 0 ? id : null;
}

export async function setDemoUserId(userId: number): Promise<void> {
  (await cookies()).set(DEMO_USER_COOKIE, String(userId), {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: 60 * 60 * 24 * 7,
  });
}

export async function clearDemoUserId(): Promise<void> {
  (await cookies()).delete(DEMO_USER_COOKIE);
}
