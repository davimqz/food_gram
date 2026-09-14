import { redirect } from "next/navigation";

import { loginAction, signupAction } from "@/app/actions";
import { LoginForm, SignupForm } from "@/components/action-form";
import { getDemoUserId } from "@/lib/session";

export default async function LoginPage() {
  if (await getDemoUserId()) redirect("/restaurants");
  return (
    <section className="page narrow">
      <p className="eyebrow">Protótipo acadêmico</p>
      <h1>Entre no seu diário gastronômico</h1>
      <p className="warning">
        Este login escolhe uma identidade por username. Não possui senha e não deve ser
        usado como autenticação em produção.
      </p>
      <div className="columns">
        <section className="panel">
          <h2>Já tenho usuário</h2>
          <LoginForm action={loginAction} />
        </section>
        <section className="panel">
          <h2>Criar usuário</h2>
          <SignupForm action={signupAction} />
        </section>
      </div>
    </section>
  );
}
