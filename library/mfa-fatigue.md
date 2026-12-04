---
slug: mfa-fatigue
weight: 60
service: Cybersecurity Consulting
service_path: /services/cybersecurity-consulting
title_en: "MFA fatigue: when 'approve' is the attack"
title_es: "Fatiga de MFA: cuando «aprobar» es el ataque"
dek_en: "Multi-factor authentication stops most account takeovers — so attackers learned to wear people down with prompts until someone taps Approve just to make it stop. Here is how that works and how to beat it."
dek_es: "La autenticación multifactor detiene la mayoría de los robos de cuentas — así que los atacantes aprendieron a cansar a la gente con avisos hasta que alguien toca Aprobar solo para que paren. Así funciona, y así se le gana."
---

<!-- en -->
## The setup

Multi-factor authentication (MFA) means signing in takes two
proofs: your password, plus a second check — often a prompt on
your phone asking you to approve the sign-in. That second
check is what makes a stolen password worth so much less.

MFA fatigue attacks the person, not the math. An attacker who
already has your password signs in again and again, and each
attempt fires another approve prompt at your phone — at
dinner, at midnight, during a meeting. The prompts are real.
The sign-in behind them is not yours. The attacker is betting
that sooner or later, to make the buzzing stop, you will tap
**Approve** — and the moment you do, they are in, with your
own approval on the record.

## The one rule that defeats it

**Never approve a sign-in you did not just start.** Not to
make it stop, not because "it is probably the system," not
because the prompt looks exactly like the real ones — it is
the real prompt; that is the point. If you did not start a
sign-in in the last minute, the correct answer is always
**Deny**, every time, no matter how many prompts arrive.

## What to do when the prompts start

- **Deny, and keep denying.** The prompts stop being useful to
  the attacker the moment it is clear you will not fold.
- **Change your password right away.** A fatigue attack means
  someone almost certainly has it — the prompts are the smoke,
  the password is the fire.
- **Check the account's signed-in devices and sessions** and
  remove anything you do not recognise.
- **Tell whoever runs your systems.** At a business, one
  person's prompt storm is an early warning for everyone.

## Making it harder to fall for

- Where your MFA offers **number matching** — typing into the
  app the number shown on the sign-in screen — turn it on. A
  remote attacker cannot see that number, so there is nothing
  to approve blindly.
- Prefer an authenticator app or a passkey over text-message
  codes where you have the choice.
- Treat a surprise prompt the way you would treat a stranger
  jiggling your front door: the answer is no, and then you go
  and check the locks.

<!-- es -->
## El montaje

La autenticación multifactor (MFA) significa que entrar pide
dos pruebas: tu contraseña, más una segunda revisión — muchas
veces un aviso en tu teléfono que te pide aprobar el inicio de
sesión. Esa segunda revisión es lo que hace que una contraseña
robada valga mucho menos.

La fatiga de MFA ataca a la persona, no a las matemáticas. Un
atacante que ya tiene tu contraseña entra una y otra vez, y
cada intento dispara otro aviso de aprobación a tu teléfono —
en la cena, a medianoche, en una reunión. Los avisos son
reales. El inicio de sesión detrás de ellos no es tuyo. El
atacante apuesta a que tarde o temprano, para que paren las
vibraciones, tocarás **Aprobar** — y en el momento en que lo
haces, ya está adentro, con tu propia aprobación en el
registro.

## La única regla que lo derrota

**Nunca apruebes un inicio de sesión que no acabes de iniciar
tú.** Ni para que pare, ni porque «probablemente es el
sistema», ni porque el aviso se ve exactamente como los
reales — es el aviso real; ese es el punto. Si no iniciaste
una sesión en el último minuto, la respuesta correcta es
siempre **Denegar**, cada vez, sin importar cuántos avisos
lleguen.

## Qué hacer cuando empiezan los avisos

- **Deniega, y sigue denegando.** Los avisos dejan de serle
  útiles al atacante en el momento en que queda claro que no
  vas a ceder.
- **Cambia tu contraseña enseguida.** Un ataque de fatiga
  significa que alguien casi seguro la tiene — los avisos son
  el humo, la contraseña es el fuego.
- **Revisa los dispositivos y sesiones con sesión iniciada**
  en la cuenta y elimina todo lo que no reconozcas.
- **Avísale a quien administre tus sistemas.** En un negocio,
  la tormenta de avisos de una persona es una alerta temprana
  para todos.

## Cómo hacerlo más difícil de caer

- Donde tu MFA ofrezca **coincidencia de número** — escribir
  en la app el número que muestra la pantalla de inicio —
  actívalo. Un atacante remoto no puede ver ese número, así
  que no hay nada que aprobar a ciegas.
- Prefiere una app autenticadora o una llave de acceso antes
  que códigos por mensaje de texto, cuando tengas la opción.
- Trata un aviso sorpresa como tratarías a un desconocido
  moviendo tu puerta principal: la respuesta es no, y luego
  vas a revisar las cerraduras.
