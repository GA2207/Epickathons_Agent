// Protège TOUT le site (page, données, PDF) par un mot de passe.
// Le mot de passe est la variable d'environnement SITE_PASSWORD, définie dans Vercel :
// il n'est jamais écrit dans le dépôt. Sans elle, l'accès est refusé.
import { next } from "@vercel/functions";
import { timingSafeEqual, createHash } from "node:crypto";

export const config = { runtime: "nodejs" };

const REALM = "Epickathons";

function sameSecret(given, expected) {
  // Comparaison en temps constant, sur des empreintes de même longueur.
  const a = createHash("sha256").update(given).digest();
  const b = createHash("sha256").update(expected).digest();
  return timingSafeEqual(a, b);
}

function deny(message) {
  return new Response(message, {
    status: 401,
    headers: {
      "WWW-Authenticate": `Basic realm="${REALM}", charset="UTF-8"`,
      "Content-Type": "text/plain; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

export default function middleware(request) {
  const expected = process.env.SITE_PASSWORD;
  if (!expected) {
    return new Response("Site non configuré : mot de passe manquant.", { status: 503 });
  }
  const header = request.headers.get("authorization") || "";
  if (!header.startsWith("Basic ")) {
    return deny("Mot de passe requis.");
  }
  let decoded = "";
  try {
    decoded = Buffer.from(header.slice(6), "base64").toString("utf8");
  } catch {
    return deny("Mot de passe requis.");
  }
  // Identifiant libre : seul le mot de passe compte.
  const password = decoded.slice(decoded.indexOf(":") + 1);
  if (!sameSecret(password, expected)) {
    return deny("Mot de passe incorrect.");
  }
  return next();
}
