// Applies the hour's colors and the stored choice before the first paint, so the page never
// flashes. A classic script in <head>, served by the app itself, so the CSP stays strict (no
// inline script). It repeats the key of src/components/appearance/appearance.ts and the hours of
// hour.ts; a test runs it at every minute of the day and checks that both agree.
{
  const [hours, minutes] = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "America/Bogota",
  })
    .format(new Date())
    .split(":")
    .map(Number);
  const minute = (hours % 24) * 60 + minutes;
  const moment =
    minute < 300 || minute >= 1081
      ? "night"
      : minute < 661
        ? "dawn"
        : minute < 901
          ? "noon"
          : "dusk";
  let stored = null;
  try {
    stored = localStorage.getItem("mi-conjunto.theme");
  } catch {
    // Storage blocked: the hour decides.
  }
  const { dataset } = document.documentElement;
  dataset.moment = moment;
  dataset.theme =
    stored === "light" || stored === "dark" ? stored : moment === "night" ? "dark" : "light";
}
