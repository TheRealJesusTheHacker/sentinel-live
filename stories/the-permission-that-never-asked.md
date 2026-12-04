---
slug: the-permission-that-never-asked
date: 2026-11-09
state: published
service: IT Services
weight: 4
bench: true
title_en: "From the bench: the Allow button that never asked"
title_es: "Desde el taller: el botón Permitir que nunca preguntó"
dek_en: "The Sentinel App's notification explainer had an Allow button that appeared to do nothing — and the real cause was years old, baked in long before the button was ever tapped. Documented from the 1.4.0 find and the 1.4.1 fix."
dek_es: "La explicación de notificaciones de la Sentinel App tenía un botón Permitir que parecía no hacer nada — y la causa real tenía años, instalada mucho antes de que alguien tocara ese botón. Documentado desde el hallazgo en la 1.4.0 y la corrección en la 1.4.1."
---

<!-- en -->
## What was wrong

In the Sentinel App, version 1.4.0, the screen that explains
notifications had an **Allow** button — and tapping it gave
no real permission prompt. The button rendered, it could be
tapped, and nothing the user would recognise as "the system
asking" ever appeared. The app's owner caught it in hand,
on a real phone, the day that version shipped.

The root cause was not in the button. For years, the app had
created its notification channels at startup, before ever
asking for permission. On Android 13 and later, that order
matters: creating channels first uses up the one implicit
permission ask the system grants an app, and what gets
recorded is a silent denial — one that then survives every
upgrade, so no later version could simply ask again.

## What we did

Version 1.4.1 fixed the flow honestly instead of pretending
the ask had happened: when permission is not held, the app
now routes the person to the system's own settings screen
for the app — the one place the permission can actually be
granted in that state — and re-checks the permission when
they return, so the app can tell the truth about whether it
can notify or not. The fixed build was verified byte-for-byte
as the build that shipped before it was offered for install.

## The lesson

A control that renders but does nothing is a defect, even
when every screen looks right. The only honest test of a
permission flow is a finger on a real device: tap the
button, watch what the system does, and believe the phone
over the preview. And when a system has silently recorded a
"no," the honest fix is to walk the person to the real
switch — not to keep redrawing the button.

<!-- es -->
## Qué estaba mal

En la Sentinel App, versión 1.4.0, la pantalla que explica
las notificaciones tenía un botón **Permitir** — y tocarlo
no producía ninguna solicitud real de permiso. El botón se
veía, se podía tocar, y nunca aparecía nada que el usuario
reconociera como «el sistema preguntando». El dueño de la
app lo descubrió en mano, en un teléfono real, el día que
esa versión se publicó.

La causa raíz no estaba en el botón. Durante años, la app
había creado sus canales de notificación al arrancar, antes
de pedir permiso jamás. En Android 13 y versiones
posteriores, ese orden importa: crear los canales primero
consume la única solicitud implícita de permiso que el
sistema concede a una app, y lo que queda registrado es una
denegación silenciosa — una que además sobrevive a cada
actualización, así que ninguna versión posterior podía
simplemente volver a preguntar.

## Qué hicimos

La versión 1.4.1 corrigió el flujo con honestidad en vez de
fingir que la pregunta había ocurrido: cuando el permiso no
está concedido, la app ahora lleva a la persona a la
pantalla de ajustes del sistema para la app — el único lugar
donde ese permiso puede concederse de verdad en ese estado —
y vuelve a revisar el permiso cuando regresa, para que la
app pueda decir la verdad sobre si puede notificar o no. La
versión corregida se verificó byte por byte como la versión
publicada antes de ofrecerla para instalar.

## La lección

Un control que se ve pero no hace nada es un defecto, aunque
todas las pantallas se vean bien. La única prueba honesta de
un flujo de permisos es un dedo en un dispositivo real: toca
el botón, mira lo que hace el sistema, y créele al teléfono
antes que a la vista previa. Y cuando un sistema ha
registrado un «no» en silencio, la corrección honesta es
llevar a la persona al interruptor real — no seguir
redibujando el botón.
