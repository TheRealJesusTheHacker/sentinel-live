---
slug: the-inspector-that-pointed-inward
date: 2026-11-09
state: published
service: Cybersecurity Consulting
weight: 15
bench: true
title_en: "From the bench: the inspector that could be pointed inward"
title_es: "Desde el taller: el inspector que podía apuntarse hacia adentro"
dek_en: "One of Sentinel's own checking tools would connect to almost any address it was handed — including addresses inside the network it ran on. We found it in our own audit, and this is what fixing it took."
dek_es: "Una de las herramientas de revisión de Sentinel se conectaba a casi cualquier dirección que le dieran — incluidas direcciones dentro de la propia red donde corría. Lo encontramos en nuestra propia auditoría, y esto fue lo que tomó corregirlo."
---

<!-- en -->
## What was wrong

Sentinel runs a site-inspector tool: give it a website address
and it connects to that site and reports what it finds — the
kind of check a security review starts with. During a full
audit of our own systems in November 2026, we read that tool
the way an attacker would, and found a real flaw in it.

The tool connected directly to whatever host it was handed,
on **any** port, with no check on where that address actually
pointed. A public website address was fine. But an internal
one worked too: the machine's own loopback address, private
network ranges, and the well-known cloud metadata address
were all accepted. It also followed redirects to new targets
without validating where they led.

The tool was never public — it sits behind sign-in, a
permission check, and a required note stating the purpose of
every run. Those barriers were real. But a checking tool that
can be aimed inward is a door waiting for a reason to open,
and "it needs a login first" is not the same as "it is safe."

## What it could have let in

A tool like this, pointed at internal addresses, can be used
to probe services that were never meant to be reached from
outside — asking internal systems questions and reading the
answers back through the tool's own reports. That class of
flaw has a name (server-side request forgery), and it is a
standard way real intrusions begin: not through the front
door, but through a trusted tool already inside.

## What we did

The fix was built and deployed on November 8, 2026, and it
works the way the tool should have worked from the start:

- Every address is **resolved first and validated**: if any
  address a name resolves to is not public, the run is
  refused, and the report says why.
- The connection is pinned to the validated address, so the
  address that was checked is the address actually contacted.
- Only the ordinary web ports — 80 and 443 — are allowed.
- Every redirect hop is validated the same way before it is
  followed.
- When a target cannot be checked safely, the tool grades it
  honestly as unavailable instead of guessing.

The fix was proven with a dedicated test battery — 32 checks,
including a listener set up on the machine itself: across
every refused lookup, that listener was never touched once.
A public target still checks normally, so the tool still does
its job.

## The lesson

Audit your own tools with the same suspicion you aim at
everyone else's. The most dangerous door in a building is
often the one installed for a good reason, by people who
meant well, that nobody thought to test from the outside.
If a tool can connect somewhere, ask where else it can
connect — before someone else does.

<!-- es -->
## Qué estaba mal

Sentinel usa una herramienta inspectora de sitios: le das la
dirección de un sitio web y se conecta a ese sitio e informa
lo que encuentra — el tipo de revisión con la que empieza un
análisis de seguridad. Durante una auditoría completa de
nuestros propios sistemas en noviembre de 2026, leímos esa
herramienta como la leería un atacante, y encontramos un
fallo real en ella.

La herramienta se conectaba directamente a cualquier equipo
que le dieran, en **cualquier** puerto, sin revisar a dónde
apuntaba de verdad esa dirección. Una dirección web pública
estaba bien. Pero una interna también funcionaba: la
dirección local de la propia máquina, los rangos privados de
red y la conocida dirección de metadatos en la nube se
aceptaban igual. También seguía redirecciones a destinos
nuevos sin validar a dónde llevaban.

La herramienta nunca fue pública — está detrás de un inicio
de sesión, una revisión de permisos y una nota obligatoria
que declara el propósito de cada uso. Esas barreras eran
reales. Pero una herramienta de revisión que puede apuntarse
hacia adentro es una puerta esperando una razón para
abrirse, y «primero pide iniciar sesión» no es lo mismo que
«es segura».

## Qué podría haber dejado entrar

Una herramienta así, apuntada a direcciones internas, puede
usarse para sondear servicios que nunca debieron ser
alcanzables desde afuera — haciendo preguntas a sistemas
internos y leyendo las respuestas a través de los propios
informes de la herramienta. Esa clase de fallo tiene un
nombre (falsificación de solicitudes del lado del servidor,
SSRF por sus siglas en inglés), y es una vía habitual por la
que empiezan las intrusiones reales: no por la puerta
principal, sino a través de una herramienta confiable que ya
está adentro.

## Qué hicimos

La corrección se construyó y se desplegó el 8 de noviembre
de 2026, y funciona como la herramienta debió funcionar
desde el principio:

- Cada dirección se **resuelve primero y se valida**: si
  alguna dirección a la que resuelve un nombre no es pública,
  el uso se rechaza, y el informe dice por qué.
- La conexión se fija a la dirección validada, así que la
  dirección revisada es la dirección contactada de verdad.
- Solo se permiten los puertos web habituales — 80 y 443.
- Cada salto de redirección se valida igual antes de
  seguirlo.
- Cuando un objetivo no puede revisarse de forma segura, la
  herramienta lo califica honestamente como no disponible en
  vez de adivinar.

La corrección se probó con una batería de pruebas dedicada
— 32 revisiones, incluido un servicio de escucha colocado en
la propia máquina: en todos los usos rechazados, ese
servicio no fue tocado ni una sola vez. Un objetivo público
sigue revisándose con normalidad, así que la herramienta
sigue haciendo su trabajo.

## La lección

Audita tus propias herramientas con la misma sospecha que
apuntas a las de los demás. La puerta más peligrosa de un
edificio suele ser la que se instaló por una buena razón,
por gente bien intencionada, y que nadie pensó en probar
desde afuera. Si una herramienta puede conectarse a algún
lugar, pregunta a qué otros lugares puede conectarse —
antes de que lo pregunte alguien más.
