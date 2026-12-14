import { permanentRedirect } from "next/navigation";

/** Vanha osoite: esittelysivu on nyt etusivu (/), docs/ESITTELYSIVU.md. */
export default function Esittely() {
  permanentRedirect("/");
}
