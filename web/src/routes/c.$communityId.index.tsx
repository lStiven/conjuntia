import { createFileRoute } from "@tanstack/react-router";
import { CommunityHomePage } from "../features/residents";

export const Route = createFileRoute("/c/$communityId/")({ component: CommunityHomePage });
