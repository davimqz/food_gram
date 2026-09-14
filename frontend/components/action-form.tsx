"use client";

import { useActionState } from "react";

import type { ActionState } from "@/lib/types";

type Action = (state: ActionState, formData: FormData) => Promise<ActionState>;

function ErrorMessage({ error }: { error: string | null }) {
  return error ? (
    <p className="error" role="alert">
      {error}
    </p>
  ) : null;
}

export function LoginForm({ action }: { action: Action }) {
  const [state, formAction, pending] = useActionState(action, { error: null });
  return (
    <form action={formAction} className="stack">
      <label htmlFor="login-username">Username</label>
      <input id="login-username" name="username" required autoComplete="username" />
      <ErrorMessage error={state.error} />
      <button disabled={pending}>{pending ? "Entrando..." : "Entrar"}</button>
    </form>
  );
}

export function SignupForm({ action }: { action: Action }) {
  const [state, formAction, pending] = useActionState(action, { error: null });
  return (
    <form action={formAction} className="stack">
      <label htmlFor="signup-name">Nome</label>
      <input id="signup-name" name="display_name" required maxLength={80} />
      <label htmlFor="signup-username">Username</label>
      <input
        id="signup-username"
        name="username"
        required
        minLength={3}
        maxLength={32}
        autoComplete="username"
      />
      <label htmlFor="signup-email">E-mail</label>
      <input id="signup-email" name="email" type="email" required autoComplete="email" />
      <label htmlFor="signup-neighborhood">Bairro (opcional)</label>
      <input
        id="signup-neighborhood"
        name="home_neighborhood"
        maxLength={80}
        autoComplete="address-level3"
      />
      <ErrorMessage error={state.error} />
      <button disabled={pending}>{pending ? "Criando..." : "Criar e entrar"}</button>
    </form>
  );
}

export function ReviewForm({ action }: { action: Action }) {
  const [state, formAction, pending] = useActionState(action, { error: null });
  return (
    <form action={formAction} className="stack">
      <label htmlFor="rating">Nota</label>
      <select id="rating" name="rating" defaultValue="5">
        {[5, 4, 3, 2, 1].map((rating) => (
          <option key={rating}>{rating}</option>
        ))}
      </select>
      <label htmlFor="review-text">Comentário</label>
      <textarea id="review-text" name="text" maxLength={2000} rows={5} />
      <ErrorMessage error={state.error} />
      <button disabled={pending}>{pending ? "Salvando..." : "Salvar avaliação"}</button>
    </form>
  );
}

export function FollowForm({ action }: { action: Action }) {
  const [state, formAction, pending] = useActionState(action, { error: null });
  return (
    <form action={formAction} className="inline-form">
      <label htmlFor="follow-username">Seguir por username</label>
      <input id="follow-username" name="username" required />
      <button disabled={pending}>{pending ? "Seguindo..." : "Seguir"}</button>
      <ErrorMessage error={state.error} />
    </form>
  );
}
