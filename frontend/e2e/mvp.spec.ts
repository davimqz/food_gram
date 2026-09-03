import { expect, test } from "@playwright/test";

const backend = process.env.BACKEND_INTERNAL_URL ?? "http://127.0.0.1:8000";

test("signup, follow, review, like and feed", async ({ page, request }) => {
  const suffix = Date.now();
  const viewer = `viewer_${suffix}`;
  const friend = `friend_${suffix}`;
  let restaurantId: number | undefined;
  let candidateId: number | undefined;
  let friendId: number | undefined;
  let viewerId: number | undefined;

  try {
    const restaurantResponse = await request.post(`${backend}/restaurants`, {
      data: {
        name: `Bistro ${suffix}`,
        cuisine: "regional",
        price_range: 2,
        address: "Rua E2E",
      },
    });
    expect(restaurantResponse.ok()).toBeTruthy();
    const restaurant = await restaurantResponse.json();
    restaurantId = restaurant.id;

    const candidateResponse = await request.post(`${backend}/restaurants`, {
      data: {
        name: `Recomendado ${suffix}`,
        cuisine: "regional",
        price_range: 2,
        address: "Rua Recomendação",
        neighborhood: "Centro",
      },
    });
    expect(candidateResponse.ok()).toBeTruthy();
    candidateId = (await candidateResponse.json()).id;

    const friendResponse = await request.post(`${backend}/users`, {
      data: { username: friend, email: `${friend}@test.com`, display_name: "Friend" },
    });
    expect(friendResponse.ok()).toBeTruthy();
    const friendUser = await friendResponse.json();
    friendId = friendUser.id;

    const reviewResponse = await request.post(`${backend}/reviews`, {
      data: {
        user_id: friendId,
        restaurant_id: restaurantId,
        rating: 5,
        text: "Excelente",
      },
    });
    expect(reviewResponse.ok()).toBeTruthy();

    await page.goto("/login");
    await page.getByLabel("Nome").fill("Viewer");
    await page.locator("#signup-username").fill(viewer);
    await page.getByLabel("E-mail").fill(`${viewer}@test.com`);
    await page.getByRole("button", { name: "Criar e entrar" }).click();
    await expect(page).toHaveURL(/\/restaurants$/);

    const viewerResponse = await request.get(`${backend}/users/by-username/${viewer}`);
    expect(viewerResponse.ok()).toBeTruthy();
    viewerId = (await viewerResponse.json()).id;

    await page.getByRole("link", { name: `Bistro ${suffix}` }).click();
    await page.getByLabel("Nota").selectOption("4");
    await page.getByLabel("Comentário").fill("Muito bom");
    await page.getByRole("button", { name: "Salvar avaliação" }).click();
    await page.getByRole("button", { name: "Curtir restaurante" }).click();
    await page.getByRole("link", { name: "Feed" }).click();
    await page.getByLabel("Seguir por username").fill(friend);
    await page.getByRole("button", { name: "Seguir" }).click();
    await expect(page.getByText("Excelente")).toBeVisible();
    await expect(page.getByText("Muito bom")).toBeVisible();
    await page.getByRole("link", { name: "Recomendações" }).click();
    await expect(page).toHaveURL(/\/recommendations$/);
    await expect
      .poll(
        async () => {
          const response = await request.get(
            `${backend}/recommendations?user_id=${viewerId}`,
          );
          const body = await response.json();
          return body.items.some(
            (item: { restaurant: { id: number } }) => item.restaurant.id === candidateId,
          );
        },
        { timeout: 10_000 },
      )
      .toBe(true);
    await page.reload();
    await expect(page.getByRole("link", { name: `Recomendado ${suffix}` })).toBeVisible();
  } finally {
    if (restaurantId !== undefined) {
      await request.delete(`${backend}/restaurants/${restaurantId}`);
    }
    if (candidateId !== undefined) {
      await request.delete(`${backend}/restaurants/${candidateId}`);
    }
    if (friendId !== undefined) {
      await request.delete(`${backend}/users/${friendId}`);
    }
    if (viewerId !== undefined) {
      await request.delete(`${backend}/users/${viewerId}`);
    }
  }
});
