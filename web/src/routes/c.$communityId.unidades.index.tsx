import { createFileRoute } from "@tanstack/react-router";
import { UnitsPage } from "../features/communities";

export const Route = createFileRoute("/c/$communityId/unidades/")({ component: UnitsPage });
