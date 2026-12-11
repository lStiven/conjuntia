import { createFileRoute } from "@tanstack/react-router";
import { CommunitiesListPage } from "../features/platform";

export const Route = createFileRoute("/plataforma/conjuntos")({ component: CommunitiesListPage });
