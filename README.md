# RAG Empresas

Una empresa sube sus documentos y les hace preguntas. Cada respuesta muestra de qué documento salió, y si algo no está en ellos, lo dice.

Es un proyecto personal, hecho para aprender y mostrar.

**[Probar la demo](https://rag-empresas.vercel.app)**, sin crear una cuenta y con documentos inventados. Está en servidores gratuitos: si nadie la usó en los últimos minutos, la primera respuesta puede tardar un par de minutos.

![Una pregunta sobre un contrato, con la fuente abierta al costado](docs/capturas/pregunta.png)

## Qué hace

- **Responde con la fuente a la vista.** Al tocarla se abre, al costado, la parte del documento de donde salió.
- **Lee casi todo:** PDF, Word, Excel, PowerPoint, CSV, texto y fotos. Las hojas escaneadas, con OCR.
- **Arma archivos.** «Armá un Excel con todos los vencimientos» devuelve un Excel. También hace Word y PDF, con el logo y los colores de la empresa.
- **Resume un documento entero y compara dos,** con cada diferencia y la frase exacta de cada uno.
- **Avisa los vencimientos** que encuentra, cuando una persona los confirma, y los pasa al calendario.
- **Carpetas privadas.** Quien no puede ver una carpeta tampoco recibe respuestas que salgan de ella.
- **Para equipos:** varias empresas, invitaciones, administradores, registro de actividad y límites por plan.

| Comparar dos propuestas | Vencimientos |
| --- | --- |
| ![Las diferencias entre dos propuestas, con la frase de cada una](docs/capturas/comparacion.png) | ![La lista de vencimientos, por fecha](docs/capturas/vencimientos.png) |

## Cómo está hecho

```mermaid
flowchart LR
    web["Web<br>Next.js, TypeScript"] -- "ingreso" --> auth["Supabase<br>usuarios"]
    web -- "pedidos con sesión" --> api["API<br>FastAPI, Python"]
    api --> db[("Supabase<br>Postgres + pgvector")]
    api --> files[("Supabase<br>archivos")]
    api --> ai["Gemini"]
    api -- "abre cada archivo" --> box["Proceso aparte<br>sin claves, con topes"]
```

Al subir un documento, la API lo lee en un proceso aparte, lo parte en fragmentos y guarda el significado de cada uno como un vector. Al preguntar, busca los más parecidos entre los que esa persona puede ver, y la IA responde solo con ellos.

Algunas decisiones, y dónde mirarlas:

| Problema | Qué hace |
| --- | --- |
| La IA puede inventar una cita | Se guardan solo las que están tal cual en el documento. Las cuentas de fechas las hace el programa ([`date_finder.py`](backend/app/date_finder.py)) |
| Al comparar, puede saltearse un cambio | El programa busca antes las frases que están en un solo documento. Lo que la IA no explica se muestra igual ([`readings.py`](backend/app/readings.py)) |
| Un archivo chico puede estar armado para agotar el servidor | Se abre en un proceso aparte, sin las claves y con tope de memoria y de tiempo ([`sandbox.py`](backend/app/sandbox.py)) |
| Olvidarse de revisar un permiso en una ruta nueva | Un test recorre todas las rutas y falla si hay una sin probar contra otra empresa ([`test_isolation.py`](backend/tests/integracion/test_isolation.py)) |
| Perder el acceso a una carpeta | Desaparecen también las respuestas viejas que la citaban, y la IA deja de tenerlas en cuenta |
| Mezclar los datos de prueba con los verdaderos | Ni la API ni la web arrancan si las direcciones no son las del entorno elegido ([`config.py`](backend/app/config.py)) |

## Pruebas

Unas 600 rápidas, y otras contra una base de verdad y en un navegador. GitHub corre todas en cada subida, con una base propia y una IA simulada, sin usar ninguna clave.

## Probarla en tu computadora

Hacen falta Python 3.13, Node.js 24 y Docker. Con la IA simulada no se necesita ninguna clave: los pasos están en [docs/desarrollo.md](docs/desarrollo.md).

Más: [publicarla gratis](docs/publicar.md) · [restaurar una copia](docs/restaurar.md) · [el plan, tarea por tarea](PLAN.md)
