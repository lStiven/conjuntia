import { createFileRoute } from "@tanstack/react-router";
import { PeoplePage } from "../features/people";

export const Route = createFileRoute("/c/$communityId/residentes")({ component: PeoplePage });
