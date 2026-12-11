import { createFileRoute } from "@tanstack/react-router";
import { PlatformHomePage } from "../features/platform";

export const Route = createFileRoute("/plataforma/")({ component: PlatformHomePage });
