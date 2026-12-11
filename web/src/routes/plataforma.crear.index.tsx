import { createFileRoute } from "@tanstack/react-router";
import { CreateCommunityPage } from "../features/platform";

// Screen 1.0, step 1. A static route: it takes precedence over the previews' `/plataforma/$section`.
export const Route = createFileRoute("/plataforma/crear/")({ component: CreateCommunityPage });
