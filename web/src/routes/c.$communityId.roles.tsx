import { createFileRoute } from "@tanstack/react-router";
import { RolesPage } from "../features/roles";

export const Route = createFileRoute("/c/$communityId/roles")({ component: RolesPage });
