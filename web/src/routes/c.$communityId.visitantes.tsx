import { createFileRoute } from "@tanstack/react-router";
import { VisitorsPage } from "../features/my-unit";

export const Route = createFileRoute("/c/$communityId/visitantes")({ component: VisitorsPage });
