import { redirect } from "next/navigation";

import { getDemoUserId } from "@/lib/session";

export default async function Home() {
  redirect((await getDemoUserId()) ? "/restaurants" : "/login");
}
