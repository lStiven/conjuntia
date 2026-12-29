import { Link } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { Deck } from "../../components/deck/Deck";
import { StateShape } from "../../components/shapes";
import { Landscape } from "../../components/landscape/Landscape";
import { SiteHeader } from "../../components/site-header/SiteHeader";
import { Icon } from "./Icon";
import "./landing.css";
import { BookingScene, ParcelScene, VisitScene, VoteScene } from "./scenes";
import { texts } from "./texts";

const SCENE_VISUALS: Record<(typeof texts.day.scenes)[number]["id"], ReactNode> = {
  visitante: <VisitScene />,
  paquete: <ParcelScene />,
  reserva: <BookingScene />,
  asamblea: <VoteScene />,
};

/** The public home page: what the product does, in plain words, and what already works. */
export function LandingPage() {
  return (
    <div className="landing">
      <div className="progress" aria-hidden="true" />
      <SiteHeader sections={texts.sections} showSignIn />
      <main>
        <div className="landing-top">
          <Landscape />
          <section id="inicio" className="wrap hero">
            <div>
              <h1 className="scene-title">{texts.hero.title}</h1>
              <p className="lead">{texts.hero.lead}</p>
              <div className="ctas">
                <Link to="/ingresar" className="btn main">
                  {texts.hero.signIn}
                </Link>
                <a href="#demo" className="btn">
                  {texts.hero.demo}
                </a>
              </div>
            </div>
            <figure className="hero-figure" aria-label={texts.hero.illustration}>
              <Deck label={texts.hero.illustration} by="peek">
                <div className="stack deck-group">
                  {texts.notes.map((note, index) => (
                    <div
                      key={note.title}
                      data-slide={note.title}
                      className="note"
                      style={{ "--i": index }}
                    >
                      <Icon name={note.icon} />
                      <div>
                        <b>{note.title}</b>
                        <span>{note.text}</span>
                      </div>
                      <time>{note.time}</time>
                    </div>
                  ))}
                </div>
              </Deck>
              <figcaption className="caption">{texts.hero.caption}</figcaption>
            </figure>
          </section>

          <section className="wrap" aria-labelledby="pocas">
            <h2 id="pocas" className="sr-only">
              {texts.quick.title}
            </h2>
            <Deck label={texts.quick.title} by="peek">
              <ul className="quick deck-group">
                {texts.quick.items.map((item, index) => (
                  <li
                    key={item.verb}
                    data-slide={item.verb}
                    className="rv"
                    style={{ "--i": index }}
                  >
                    <Icon name={item.icon} />
                    <b>{item.verb}</b>
                    <span className="detail">{item.text}</span>
                  </li>
                ))}
              </ul>
            </Deck>
          </section>
        </div>

        <section id="resuelve" className="block wrap" aria-labelledby="resuelve-titulo">
          <div className="head rv">
            <h2 id="resuelve-titulo">{texts.roles.title}</h2>
            <p className="lead">{texts.roles.lead}</p>
          </div>
          <Deck label={texts.roles.title} by="peek">
            <div className="roles deck-group">
              {texts.roles.items.map((role, index) => (
                <article
                  key={role.title}
                  data-slide={role.title}
                  className="card rv"
                  style={{ "--i": index }}
                >
                  <h3>{role.title}</h3>
                  <p>{role.lead}</p>
                  <ul>
                    {role.points.map((point) => (
                      <li key={point}>{point}</li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </Deck>
        </section>

        <section id="dia" className="day" aria-labelledby="dia-titulo">
          <div className="wrap">
            <div className="head day-head">
              <h2 id="dia-titulo" className="rv">
                {texts.day.title}
              </h2>
              <p className="lead rv">{texts.day.lead}</p>
            </div>
            <Deck label={texts.day.title} by="peek">
              {texts.day.scenes.map((scene) => (
                <article key={scene.id} data-slide={scene.title} className="scene">
                  <div className="tx">
                    <p className="time">
                      {scene.time}
                      <small> {scene.period}</small>
                    </p>
                    <h3>{scene.title}</h3>
                    <p>{scene.text}</p>
                    <p className="state-tag">
                      <StateShape shape="pending" />
                      {scene.state}
                    </p>
                  </div>
                  <div className="stage">{SCENE_VISUALS[scene.id]}</div>
                </article>
              ))}
            </Deck>
          </div>
        </section>

        <section id="empezar" className="block wrap" aria-labelledby="empezar-titulo">
          <div className="head rv">
            <h2 id="empezar-titulo">{texts.start.title}</h2>
            <p className="lead">{texts.start.lead}</p>
            <p className="state-tag">
              <StateShape shape="info" />
              {texts.start.available}
            </p>
          </div>
          <Deck label={texts.start.title} by="peek">
            <ol className="steps deck-group">
              {texts.start.steps.map((step, index) => (
                <li
                  key={step.title}
                  data-slide={step.title}
                  className="step rv"
                  style={{ "--i": index }}
                >
                  <h3>{step.title}</h3>
                  <p>{step.text}</p>
                </li>
              ))}
            </ol>
          </Deck>
        </section>

        <section id="estado" className="block wrap flush" aria-labelledby="estado-titulo">
          <div className="head rv">
            <h2 id="estado-titulo">{texts.status.title}</h2>
            <p className="lead">{texts.status.lead}</p>
          </div>
          <Deck label={texts.status.title} by="peek">
            <div className="status deck-group">
              <div data-slide={texts.status.todayTitle} className="card rv" style={{ "--i": 0 }}>
                <h3>{texts.status.todayTitle}</h3>
                <ul>
                  {texts.status.today.map((name) => (
                    <li key={name}>
                      <span>{name}</span>
                      <span className="state-tag ok">
                        <StateShape shape="ok" />
                        {texts.status.available}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
              <div data-slide={texts.status.nextTitle} className="card rv" style={{ "--i": 1 }}>
                <h3>{texts.status.nextTitle}</h3>
                <ul>
                  {texts.status.next.map((item) => (
                    <li key={item.name}>
                      <span>{item.name}</span>
                      <span>{item.when}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </Deck>
        </section>

        <section id="demo" className="block wrap flush" aria-labelledby="demo-titulo">
          <div className="demo">
            <div className="head rv">
              <h2 id="demo-titulo">{texts.demo.title}</h2>
              <p className="lead">{texts.demo.lead}</p>
            </div>
            {/* No endpoint exists for this request (web/CLAUDE.md): nothing is sent and no success state is shown. */}
            <form
              className="card rv"
              style={{ "--i": 1 }}
              onSubmit={(event) => {
                event.preventDefault();
              }}
            >
              <label className="field">
                {texts.demo.name}
                <input type="text" name="name" autoComplete="name" />
              </label>
              <label className="field">
                {texts.demo.email}
                <input type="email" name="email" autoComplete="email" />
              </label>
              <label className="field">
                {texts.demo.community}
                <input type="text" name="community" />
              </label>
              <label className="field">
                {texts.demo.units}
                <input type="text" name="units" inputMode="numeric" />
              </label>
              <button type="submit" className="btn main demo-submit">
                {texts.demo.submit}
              </button>
              <output className="notice info">
                <StateShape shape="info" />
                {texts.demo.notSent}
              </output>
            </form>
          </div>
        </section>
      </main>
      <footer className="landing-footer">
        <div className="wrap">
          <p>{texts.footer.brand}</p>
          <p>{texts.footer.law}</p>
        </div>
      </footer>
    </div>
  );
}
