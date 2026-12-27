<div align="center">

# NX2Apple — Windows Dark Glass

### La UI de macOS, tal cual, en Windows

**Fork de [LNPANDY/NX2Apple](https://github.com/LNPANDY/NX2Apple) mantenido por [KanekiCuba0](https://github.com/KanekiCuba0)**

[![Release](https://img.shields.io/github/v/release/KanekiCuba0/NX2Apple?label=Release&color=f5e9d3)](https://github.com/KanekiCuba0/NX2Apple/releases/latest)
[![Descargas](https://img.shields.io/github/downloads/KanekiCuba0/NX2Apple/total?label=Descargas)](https://github.com/KanekiCuba0/NX2Apple/releases)
[![Licencia MIT](https://img.shields.io/badge/Licencia-MIT-blue)](LICENSE)
[![Proyecto principal](https://img.shields.io/badge/Proyecto%20principal-LNPANDY%2FNX2Apple-black)](https://github.com/LNPANDY/NX2Apple)

**[⬇ Descargar la última Release para Windows](https://github.com/KanekiCuba0/NX2Apple/releases/latest)**

</div>

> **In English:** this is a personal fork of [LNPANDY/NX2Apple](https://github.com/LNPANDY/NX2Apple) focused on the Windows build. Its goal is simple. The Windows launcher should look and feel exactly like the macOS Dark Glass launcher, with the same top bar, hero library, expanding search and settings layout. Download `NX2Apple-windows-x64.zip` from [Releases](https://github.com/KanekiCuba0/NX2Apple/releases/latest), unzip it and run `NX2Apple.exe`. You need your own game dumps and your own `prod.keys`. Nothing is bundled. Full upstream documentation lives in the [main project](https://github.com/LNPANDY/NX2Apple).

![Biblioteca con héroe](frontend-qt/docs/images/biblioteca-heroe.png)

<p align="center"><i>La biblioteca de este fork en Windows. Portadas de ejemplo genéricas, sin material de ningún juego real.</i></p>

---

## Qué es este fork

NX2Apple convierte tus propios juegos de Switch en apps para iPhone y iPad sin emulador. El código del juego corre nativo y Metal lo dibuja. La app de escritorio hace toda la compilación en pocos clics y guarda tus juegos en una biblioteca con botón principal, como una consola.

El proyecto principal tiene dos launchers. El de macOS es SwiftUI y es el que se ve en los videos. El de Windows es Qt con PySide6 y comparte motor, textos y colores, pero su experiencia no era la misma.

**Este fork existe para cerrar esa brecha.** La meta es que abrir la app en Windows se sienta igual que abrirla en Mac. Mismo layout, mismas proporciones, misma tipografía Manrope, mismo acento crema sobre negro y las mismas pantallas. El motor es el del proyecto principal, actualizado a la v1.5.7 (hotfix de Windows incluido). Este fork cambia la capa visual y de navegación de `frontend-qt/` y el progreso en tiempo real.

## Qué cambia frente al proyecto principal

Todo esto ya está en este fork y no está, o no estaba así, en la build de Windows del principal:

- **Barra superior como macOS, sin barra lateral.** Wordmark NX2Apple a la izquierda, segmentado de cristal Biblioteca | Compilaciones centrado, y a la derecha lupa, juegos compatibles, actividad y engranaje. Contenido a todo ancho debajo, igual que en el video de la app de Mac.
- **Héroe de biblioteca a todo ancho.** Arte del juego elegido con degradado a negro, título enorme abajo a la izquierda, estado con punto de color y píldora crema como botón principal. Debajo, «Tu colección» con tarjetas 16:9.
- **Biblioteca vacía calcada de Mac.** Título gigante a la izquierda, píldora crema «+ Compila tu primer juego», píldora de cristal para añadir una carpeta existente y fila de tarjetas fantasma.
- **Buscador expansible en la barra.** Círculo de cristal con lupa que se abre al campo de búsqueda en la propia barra superior. Clic o `Ctrl+F` para abrir y `Esc` para cerrar y limpiar.
- **Juegos compatibles.** Diálogo buscable con todos los perfiles reales del motor, marca «✓ En tu biblioteca», distintivo Switch 2, versión del perfil, notas y botón «Mostrar en la biblioteca». Icono en la barra o `Ctrl+G`.
- **Registro de actividad.** Diálogo con estadísticas de la biblioteca y el registro en vivo, copiable y exportable. Icono en la barra o `Ctrl+L`.
- **Filtros y orden de biblioteca como Mac.** Míos / Creados / iOS y orden Recientes / Nombre, ambos guardados entre sesiones con las mismas claves que usa la app de Mac.
- **Ajustes por categorías.** General · Biblioteca · Controles · Herramientas, una categoría visible a la vez, como en macOS.
- **Atajos de teclado.** `Ctrl+F` buscar, `Ctrl+1` biblioteca, `Ctrl+2` compilaciones, `Ctrl+3` ajustes, `Ctrl+G` juegos compatibles, `Ctrl+L` actividad, `Ctrl+R` volver a explorar y `Ctrl+,` ajustes.
- **Releases de Windows automáticas.** Workflow propio que compila solo en `windows-latest`, sin runner de Mac, y publica la Release con `NX2Apple-windows-x64.zip` listo para bajar. Se lanza con un tag `v*` o a mano desde Actions.
- **Lanzador rápido `.bat`.** `NX2Apple-DarkGlass.bat` instala PySide6 y dependencias y abre la app sin consola, para quien corre desde el código.

Lo que no se puede igualar en Windows y no se simula roto: el cristal real de macOS con blur del fondo (en Qt es superficie sólida del mismo color con línea fina), los semáforos de ventana de Mac (quedan minimizar, maximizar y cerrar de Windows), los SF Symbols (iconos SVG equivalentes de línea fina) y lo que depende de Apple, como iCloud o el Console Mode con gamepad.

## Fotos de la app

| Biblioteca vacía | Compilaciones |
| --- | --- |
| ![Biblioteca vacía](frontend-qt/docs/images/biblioteca-vacia.png) | ![Compilaciones](frontend-qt/docs/images/builds.png) |

| Ajustes por categorías | Juegos compatibles |
| --- | --- |
| ![Ajustes](frontend-qt/docs/images/ajustes.png) | ![Juegos compatibles](frontend-qt/docs/images/juegos-compatibles.png) |

<p align="center"><i>Capturas reales de la UI Qt de este fork con datos de ejemplo. Las portadas son degradados genéricos creados para la captura.</i></p>

## Descargar y usar

1. Entra a **[Releases](https://github.com/KanekiCuba0/NX2Apple/releases/latest)** y baja `NX2Apple-windows-x64.zip`.
2. Descomprime el zip en una carpeta tuya, por ejemplo `C:\NX2Apple`.
3. Abre **`NX2Apple.exe`**. Si Windows SmartScreen avisa, pulsa «Más información» y después «Ejecutar de todas formas». La app no está firmada con certificado de pago.
4. Sigue la configuración inicial. La app revisa sus dependencias y instala lo que puede con un clic. Las Metal Developer Tools de Apple se descargan con tu propio Apple ID cuando la app te lo pida.
5. Elige tu juego, su actualización y DLC si los tienes, y tu `prod.keys`. Elige destino iPhone / iPad y pulsa compilar. La pantalla muestra las etapas reales y el tiempo que falta. Una compilación detenida continúa donde quedó.

Requisitos:

- **Windows 10 u 11 de 64 bits.**
- **Tus propios dumps de juego** en NSP o XCI y **tu propio `prod.keys`** sacado de tu consola. Nada viene incluido, nada se descarga por ti y nada se busca en internet. Los juegos de Switch 2 en carpeta o `.nup` no necesitan `prod.keys`.
- **iPhone o iPad con iOS 26 o posterior** para instalar el resultado. Dispositivos más viejos no están probados.

## Correr desde el código

Si prefieres no usar la Release:

```bat
git clone https://github.com/KanekiCuba0/NX2Apple.git
cd NX2Apple
NX2Apple-DarkGlass.bat
```

El `.bat` instala PySide6 y las dependencias de Python y abre la app sin consola. Necesitas Python 3.12 o posterior en el PATH con el lanzador `py`.

## Compilar la Release tú mismo

La Release de este fork se compila en GitHub Actions, sin Mac:

1. En tu copia del repo, ve a **Actions → Windows Release → Run workflow**.
2. Escribe la versión, por ejemplo `v1.5.7-darkglass.1`, y ejecútalo.
3. El workflow instala Python 3.12, PySide6 y PyInstaller en `windows-latest`, sincroniza el árbol del motor, empaqueta `NX2Apple.exe` con textos y fuentes dentro, mete el motor y las wheels en el zip y publica la Release con ese tag.

También se dispara solo si empujas un tag `v*`. El workflow vive en `.github/workflows/windows-release.yml`.

Para compilar a mano en tu PC, la guía completa del front end Qt está en [frontend-qt/README.md](frontend-qt/README.md) y la del proyecto en [BUILDING.md](BUILDING.md).

## Estado y roadmap

Estado actual:

- ✅ UI Dark Glass calcada de macOS y del video, verificada renderizando cada pantalla
- ✅ Juegos compatibles, registro de actividad, filtros, orden y ajustes por categorías
- ✅ Releases de Windows automáticas publicadas desde este fork
- ✅ Motor de compilación intacto, el mismo del proyecto principal

Siguiente, en orden:

- [ ] Seguir puliendo detalles visuales contra la app de Mac en cada versión nueva del principal
- [ ] Mantener el fork al día con upstream sin perder los cambios de UI
- [ ] Probar la compilación real de más juegos y anotar qué falla en Windows
- [ ] Acercar más pantallas secundarias a su equivalente de Mac cuando upstream las mueva

## Proyecto principal

Este fork no reemplaza al proyecto principal. Todo el trabajo pesado es suyo y de [nxnative](https://github.com/seedds/nxnative), que hace la reescritura de código, el host de Horizon, NVN sobre Metal y el perfil de cada juego.

- **Proyecto principal:** [github.com/LNPANDY/NX2Apple](https://github.com/LNPANDY/NX2Apple), con la app de Mac, la de iPhone, la lista de juegos y la documentación completa en varios idiomas
- **Juegos compatibles y estado por título:** [GAMES.md](GAMES.md) y la [página del proyecto](https://lnpandy.github.io/NX2Apple/)
- **Cambios por versión:** [CHANGELOG.md](CHANGELOG.md)
- **Cómo compilar desde cero:** [BUILDING.md](BUILDING.md)
- **Contribuir:** [CONTRIBUTING.md](CONTRIBUTING.md). Los arreglos del motor y los perfiles de juego van a [seedds/nxnative](https://github.com/seedds/nxnative), no aquí

Si tu problema es del motor, de un juego concreto o de la app de Mac o iPhone, repórtalo en el proyecto principal. Si es de la UI de Windows de este fork, repórtalo aquí.

## Créditos y licencia

- **[LNPANDY](https://github.com/LNPANDY) y contribuidores de NX2Apple**, por el launcher, el front end Qt y todo el proyecto principal
- **[seedds/nxnative](https://github.com/seedds/nxnative)**, por el motor que hace el trabajo real
- **KanekiCuba0**, por este fork y la paridad visual de Windows con macOS

Licencia **MIT**, igual que el proyecto principal. El texto completo está en [LICENSE](LICENSE) y el origen del proyecto en [NOTICE](NOTICE). Conserva ambos si redistribuyes.

## Aviso importante

- Necesitas **tus propios juegos y tus propias claves**. Este repo no incluye juegos, ni `prod.keys`, ni material de Nintendo, y no te ayuda a conseguirlos.
- NX2Apple no es un emulador y no está afiliado a Nintendo. Switch y Nintendo son marcas de Nintendo.
- Usa esto solo con copias de juegos que posees. Lo que hagas con tus archivos es tu responsabilidad.
