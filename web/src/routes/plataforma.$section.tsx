import { createFileRoute } from "@tanstack/react-router";
import { PlatformPreviewPage } from "../features/platform";

// The platform sections that are not connected yet; a finished one gets its own static route.
export const Route = createFileRoute("/plataforma/$section")({ component: PlatformPreviewPage });
