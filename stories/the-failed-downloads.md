---
slug: the-failed-downloads
date: 2026-11-08
state: published
service: Virus & Malware Removal
weight: 5
bench: true
title_en: "From the bench — unresolved: the downloads that all failed"
title_es: "Desde el taller — sin resolver: las descargas que fallaban"
dek_en: "Every download on this machine failed the same way — and the tool meant to protect it would not even open. This one is still on the bench, and we are publishing it unfinished on purpose."
dek_es: "Todas las descargas en esta máquina fallaban igual — y la herramienta que debía protegerla ni siquiera abría. Este caso sigue en el taller, y lo publicamos sin terminar a propósito."
---

<!-- en -->
## What was wrong

An HP all-in-one running Windows 11 where every browser
download failed the same way. In both Opera GX and Edge,
each download ended with the same message: "Virus scan
failed". Windows Defender, the tool meant to protect the
machine, would not load at all. An outdated security driver
was identified as a suspect.

## What we did

Full driver updates were installed. DISM was run, after
attempts that hit Error 87, followed by sfc /scannow,
chkdsk /f, and a reboot. There was partial progress only:
a note from the bench at the time that "it's working now"
referred to the DISM step, not to the machine as a whole.

## The lesson

If your downloads keep failing with "Virus scan failed",
do not keep retrying random remedies, and do not disable your
security tools to force a download through. That message
means the check that is supposed to happen did not happen;
the safer move is to get the machine looked at.

This case is published unfinished, on purpose. The repair
was never confirmed finished, and the case stays open.
Real bench work includes cases like this one, and we would
rather show one honestly than only show the wins.

<!-- es -->
## Qué estaba mal

Una HP todo en uno con Windows 11 donde todas las descargas
del navegador fallaban igual. Tanto en Opera GX como en
Edge, cada descarga terminaba con el mismo mensaje: "Virus
scan failed" (la revisión de virus falló). Windows Defender,
la herramienta que debía proteger la máquina, no cargaba en
absoluto. Se identificó un controlador de seguridad
desactualizado como sospechoso.

## Qué hicimos

Se instalaron actualizaciones completas de controladores.
Se ejecutó DISM, después de intentos que dieron el Error
87, seguido de sfc /scannow, chkdsk /f y un reinicio. Solo
hubo un avance parcial: una nota del taller de ese momento
de que "ya funciona" se refería al paso de DISM, no a la
máquina en su conjunto.

## La lección

Si tus descargas siguen fallando con "Virus scan failed",
no sigas probando arreglos al azar y no desactives tus
herramientas de seguridad para forzar una descarga. Ese
mensaje significa que la revisión que debía ocurrir no
ocurrió; lo más seguro es hacer revisar la máquina.

Este caso se publica sin terminar, a propósito. Nunca se
confirmó que la reparación quedara terminada, y el caso
sigue abierto. El trabajo real de taller incluye casos
como este, y preferimos mostrar uno con honestidad que
mostrar solo los éxitos.
