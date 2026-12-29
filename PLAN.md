# Plan de mejoras para empresas

Rama de trabajo: `mejoras-empresa`. Escrito el 24/12/2026 sobre el commit `a46c1d9`. Las tareas marcadas con [x] están hechas, aprobadas y subidas a la rama.

- [Decisiones que tenés que tomar](#decisiones-que-tenés-que-tomar)
- [Qué falta para poder probar todo](#qué-falta-para-poder-probar-todo)
- [Cómo pasa a la app verdadera](#cómo-pasa-a-la-app-verdadera)
- [Cómo se trabaja](#cómo-se-trabaja)
- [Lo que encontré en el código](#lo-que-encontré-en-el-código)
- [Orden de las etapas](#orden-de-las-etapas)
- Etapas: [0 Entorno](#0-entorno-de-pruebas) · [1 Copias](#1-copias-de-seguridad) · [2 Reemplazar](#2-reemplazar-documentos) · [3 Administradores](#3-varios-administradores) · [4 Actividad](#4-registro-de-actividad) · [5 Vencimientos](#5-aviso-de-vencimientos) · [6 Documentos enteros](#6-resumir-y-comparar-documentos-enteros) · [7 Imagen](#7-word-y-pdf-con-la-imagen-de-la-empresa) · [8 Chat](#8-chat) · [9 Google Drive](#9-google-drive-solo-planificado) · [10 Calendario](#10-vencimientos-en-el-calendario) · [11 Publicar](#11-publicar-la-demo)

## Decisiones que tenés que tomar

Las que dicen **frena** hay que contestarlas antes de esa etapa. En las demás, si no decís nada, se hace lo recomendado.

| # | Decisión | Recomendado | Afecta |
| --- | --- | --- | --- |
| D1 | **Decidido el 24/12/2026: Docker en esta compu.** Dónde probar sin tocar producción | Instalar Docker Desktop en esta compu y correr ahí una copia local de Supabase. Es gratis y queda aislada. La alternativa es pagar Supabase Pro para tener otro proyecto: el plan gratis permite dos activos y ya están usados (`rag-empresas` y `vernatizaciones-produccion`) | Todo |
| D2 | **Frena la primera copia real.** Dónde se guardan las copias | Cloudflare R2: 10 GB gratis, sin costo por descargar, y permite bloquear el borrado por una cantidad de días. Puede pedir una tarjeta al activarlo. Alternativa: Backblaze B2, también con 10 GB gratis | 1 |
| D3 | **Frena la primera copia real.** Quién guarda la clave de las copias | Vos, en dos lugares distintos (un gestor de contraseñas y un papel). Si se pierde, las copias no se pueden abrir: nadie la puede recuperar | 1 |
| D4 | Cada cuánto y por cuánto tiempo | Una copia por día. Se guardan las de los últimos 30 días y una por mes durante un año | 1 |
| D5 | **Frena el uso con documentos reales.** Pasar Gemini al plan pago | Sí, antes de subir contratos, pólizas o sueldos. En el plan gratis, Google usa el contenido para mejorar sus productos; en el pago, no | 5, 6 |
| D6 | Quién puede reemplazar un documento | Quien lo subió o un administrador, igual que para borrarlo | 2 |
| D7 | Qué pasa con las respuestas viejas al reemplazar | Se conservan, con el aviso "usó una versión anterior", y la IA deja de tenerlas en cuenta | 2 |
| D8 | Un administrador puede sacarle el rol a otro | Sí, a cualquiera, mientras quede al menos uno. Queda anotado en el registro | 3 |
| D9 | Cuánto dura el registro de actividad | Sin vencimiento por ahora. Guarda correos, así que hay que definirlo antes de publicar | 4 |
| D10 | Con cuánta anticipación avisar un vencimiento | 30 días para toda la empresa, y se puede cambiar en cada fecha | 5 |
| D11 | Quién confirma las fechas detectadas | Quien subió el documento o un administrador | 5 |
| D12 | Cuántos documentos enteros por mes y de qué tamaño | 30 por empresa, y hasta 400 mil caracteres por pedido (unas 130 páginas). Con los precios de hoy son hasta unos 6 centavos de dólar por pedido: menos de 2 dólares por empresa y por mes | 6 |
| D13 | **Frena la etapa 9.** Drive: elegir archivos o sincronizar una carpeta entera | Empezar por elegir archivos. Leer carpetas enteras necesita un permiso que Google exige auditar todos los años | 9 |
| D14 | **Decidido el 24/12/2026: ocultarlas.** Qué ve en sus chats viejos quien pierde el acceso a una carpeta privada | Ocultarle las respuestas y los archivos que usaron esos documentos, con el aviso "Usó documentos que ya no podés ver". Hoy los sigue viendo. Si recupera el acceso, vuelven a aparecer | 0, 2 |

## Qué falta para poder probar todo

| Qué | Para qué | Quién |
| --- | --- | --- |
| Docker Desktop, que además instala WSL y pide reiniciar. Hoy no está ninguno de los dos | Base, login y archivos de prueba en esta compu | Vos aceptás la instalación; el resto lo hace Claude |
| Una clave de Gemini **de otro proyecto** de Google AI Studio | Probar con la IA real sin gastar el cupo de producción: el cupo es por proyecto, no por clave | Vos la creás y la pegás en `backend/.env.pruebas` |
| Cuenta en el lugar de las copias (D2), con su depósito y una clave de acceso | La primera copia real | Vos |
| Contraseña de la base de producción. Si no la tenés, se genera otra en Supabase > Database: la app no la usa | Lo mismo | Vos la cargás como secreto en GitHub; nunca en el chat |
| Claves S3 de Supabase > Storage | Copiar los archivos subidos | Vos, igual que la anterior |
| Dos o tres documentos parecidos a los que usarían tus clientes, sin datos reales | Medir si detecta bien las fechas y si los resúmenes no saltean nada. Mientras tanto se usan inventados | Vos, si tenés |

Esta compu tiene 2 núcleos y 12 GB de memoria. Alcanza para la copia local apagando lo que no se usa, pero va a ir lenta: por eso las pruebas completas corren además en GitHub.

**No se va a poder probar todavía:** que las copias corran solas todos los días (GitHub solo ejecuta tareas programadas desde `main`, así que hay que pasar la etapa 1 a `main` primero) y cómo se comporta con muchas empresas a la vez.

## Cómo pasa a la app verdadera

**Hecho el 28/12/2026.** Las etapas 0 a 8, salvo T1.5, y la 10 están en `main`, y la app verdadera (`serve.py produccion`) se prende desde ahí. Su base ya tiene las diez migraciones que van de `20261224180500` a `20261227050000`: se comparó con la de pruebas y son iguales en tablas, reglas, funciones y permisos. No se perdió ningún dato.

Falta:

1. Hacer la primera copia real y comprobar que se puede restaurar (T1.5, D2 y D3). El 27/12/2026 dijiste que la app verdadera tiene solo pruebas: mientras sea así, puede esperar. **Tiene que estar hecho antes de cargar datos que importen.**
2. Con esas claves cargadas, volver a prender en GitHub `Copia de seguridad`, `Control de las copias` y `Prueba de restauración`. Quedaron apagados: sin claves fallan y avisan por correo todos los días.

Para otros cambios en esa base: con la app apagada y de a uno. Si el cambio borra o reemplaza algo, Supabase pide confirmarlo en un cartel que dura 10 minutos, así que tenés que estar.

Antes de subir documentos reales: Gemini pago (D5). Antes de publicar: cuánto dura el registro de actividad (D9).

## Cómo se trabaja

Desde el 26/12/2026, a pedido tuyo, sin subagentes. La sesión principal hace una tarea por vez:

1. La programa, con sus tests.
2. Corre en esta compu las pruebas de lo que cambió, la mira en el navegador si cambia algo que se ve, y busca cómo romperla: datos de otra empresa, carpetas privadas, permisos y claves.
3. Marca la tarea en este archivo, hace el commit y lo sube a la rama. GitHub corre la tanda completa: hasta que dé verde, la tarea no está terminada (desde el 27/12/2026, a pedido tuyo, para no correr todo dos veces).

Hasta T0.6, cada tarea la hizo `programador` y la aprobaron `revisor` y `seguridad` (`.claude/agents/`). Siguen ahí por si los querés volver a usar.

### Reglas para todas las tareas

- **Producción no se toca.** El proyecto `cdxdhwmzuhavvqspccug` no se lee, no se escribe y no recibe migraciones durante el desarrollo. No se usa `supabase link` contra él ni ningún comando con `--remote`.
- Pasar una etapa a producción es un paso aparte: con tu autorización, después de una copia de seguridad comprobada (etapa 1), y con las migraciones ya probadas en la base local.
- Los 142 tests actuales siguen pasando. No se borran, saltean ni aflojan. Si una tarea cambia a propósito algo que un test comprueba, tiene que estar escrito acá.
- Todo permiso se valida en el backend. Lo ajeno responde **404, igual que si no existiera**.
- El cambio y su anotación en el registro van en la misma transacción: pasan los dos o ninguno.
- Las tablas nuevas nacen con RLS, sin políticas y sin permisos para `anon` ni `authenticated`. Las funciones, con `search_path` vacío y solo para `service_role`.
- Lo que la IA lee son datos: una orden escondida en un documento no puede cambiar permisos, avisos ni destinatarios.
- Claves, copias y documentos reales nunca van al repositorio ni a los registros.
- Textos en español rioplatense, claros para alguien que no sabe de sistemas. Se mantiene el diseño actual.

### Terminado quiere decir

Pasan los tests del backend, los de integración contra la base de prueba, los de punta a punta, los tipos, el lint y la compilación; se cumple cada criterio de la tarea; se buscó cómo romperla; y el README cuenta lo nuevo.

## Lo que encontré en el código

Condiciona cómo hay que hacer las cosas:

1. **Los tests no prueban la base de verdad.** Usan una imitación en memoria (`backend/tests/helpers.py`), así que las funciones SQL, los permisos y las carreras entre dos pedidos solo se probaron a mano. Varias etapas dependen justamente de eso.
2. **Hay un solo entorno.** `backend/app/config.py:9` siempre lee `backend/.env`, que apunta a producción.
3. **La respuesta en vivo abriría una puerta para usar la IA gratis.** Lo comprobé: `quota()` devuelve el cupo si el pedido se corta a mitad. Hoy no pasa, porque la respuesta sale entera; con respuesta en vivo, alcanzaría con cerrar la pestaña justo antes del final. Además, el freno de 4 pedidos por persona (`backend/app/limits.py:97`) se libera antes de empezar a transmitir.
4. **Reemplazar un documento no alcanza para que el chat lo olvide.** La IA recibe las últimas 6 respuestas del chat (`backend/app/questions.py:148`), y ahí quedan los precios viejos.
5. **No queda anotado con qué documentos se armó cada archivo.** Solo se guardan hasta 12 fuentes (`backend/app/file_requests.py:16`), así que no se puede saber con certeza qué quedó desactualizado.
6. **Ya hoy una empresa puede quedar sin administrador**: si se borra la cuenta de esa persona desde Supabase, su lugar en la empresa se borra en cascada.
7. **El tope de 5 empresas cuenta las que administrás, no las que creaste.** Si te nombran administrador en otras, dejarías de poder crear la tuya.
8. **La lista de chats muestra 100** (`backend/app/conversations.py:24`). Los anteriores existen, pero no se llega a ellos.
9. **Las imágenes que están dentro de un Word, o en una página de PDF que además tiene texto, no se leen**, y la app no lo avisa. Importa para decir que un documento se leyó completo.
10. **Solo la ruta de documentos acepta archivos** (`backend/app/limits.py:44`). El resto corta en 256 KB, así que el logo necesita su propio permiso.
11. **Si el servidor se reinicia mientras lee un documento, queda "Leyendo…" para siempre.**

## Orden de las etapas

| Orden | Etapa | Depende de | Por qué en ese lugar |
| --- | --- | --- | --- |
| 1º | 0. Entorno de pruebas | D1 | Sin esto no se puede probar nada sin tocar producción |
| 2º | 1. Copias de seguridad | 0 | Antes de cambiar la base de producción tiene que haber una copia que se sepa restaurar |
| 3º | 4. Registro de actividad | 0 | Las dos que siguen anotan ahí |
| 4º | 3. Varios administradores | 4 | |
| 5º | 2. Reemplazar documentos | 4 | |
| 6º | 8. Chat | 0 | Cambia cómo se responde; conviene antes de la 6 |
| 7º | 6. Documentos enteros | 2, 8 | Usa la respuesta en vivo y las versiones |
| 8º | 5. Vencimientos | 2 | Al reemplazar un documento cambian sus fechas |
| 9º | 7. Imagen de la empresa | 0 | Independiente |
| — | 9. Google Drive | 2, 4 y D13 | Solo planificado |
| 10º | 10. Calendario | 5 | Agregada el 28/12/2026 |

---

## 0. Entorno de pruebas

No estaba en el pedido, pero sin esto no se puede cumplir "nunca producción".

- [x] **T0.1 Copia local de Supabase**
  - `supabase/config.toml` con las mismas reglas que producción: correo confirmado y contraseñas de 8 caracteres con letras y números. Los correos se ven en la bandeja local, no salen.
  - `APP_ENV` (`pruebas` o `produccion`, obligatorio) decide qué archivo de claves se lee. `backend/.env.pruebas` queda fuera de git, que ya ignora `.env.*`.
  - Datos de prueba: empresas A y B; en A, dos administradores y dos miembros; una carpeta privada; documentos inventados.
  - Criterios:
    1. Con un comando se crea la base desde cero con todas las migraciones, y con otro se borra.
    2. Con `APP_ENV=pruebas`, el servidor **no arranca** si la dirección de Supabase no es de esta computadora.
    3. `GET /environment` responde `{"environment": "pruebas"}` en pruebas y 404 en producción. `GET /health` no cambia.
    4. La app real (puertos 3000 y 8000) y la de pruebas (3010 y 8010) pueden estar prendidas a la vez sin mezclarse. `.claude/launch.json` tiene las cuatro.
- [x] **T0.2 Tests contra la base de verdad**
  - `backend/tests/integracion/`, con la IA simulada. Cubre primero lo que ya existe: aislamiento entre empresas, carpetas privadas, límites de uso con 10 pedidos a la vez, invitaciones y tope de empresas.
  - Criterios: si la base no está prendida, **fallan**, no se saltean; cada test crea sus datos y no depende del orden.
- [x] **T0.3 Tests de punta a punta en el navegador**
  - Playwright en `frontend/e2e/`, contra el entorno de pruebas. La IA simulada solo se puede activar con `APP_ENV=pruebas`.
  - Primer recorrido (E2E-0): crear cuenta, confirmar el correo, crear empresa, subir un documento, preguntar, abrir la fuente, armar y bajar un Excel, invitar a alguien, y que esa persona entre y no vea la carpeta privada.
- [x] **T0.4 Todo junto en GitHub**
  - En cada subida a la rama corren todas las pruebas, con Supabase dentro de la máquina de GitHub. Sin claves de producción.
  - Criterios: un test roto deja la subida en rojo; las herramientas externas van fijadas a una versión exacta; una subida nueva cancela la corrida anterior.
- [x] **T0.5 Documentos trabados al reiniciar**
  - Al arrancar, lo que quedó a medio leer pasa a "No se pudo leer", con el motivo, y se devuelve su cupo.
  - Prueba: cortar el servidor mientras lee y volver a prenderlo.
  - Empieza a funcionar en producción cuando se aplique su migración. Hasta entonces la API prende igual y lo anota en el registro.
- [x] **T0.6 Perder el acceso a una carpeta también tapa lo viejo** (D14)
  - Apareció al revisar T0.2: quien pierde una carpeta privada ya no ve sus documentos, pero en sus chats quedan las respuestas y los archivos armados con ellos, y ese texto se le vuelve a mandar a la IA.
  - Criterios: si alguna fuente guardada está en una carpeta que la persona no ve, no se le muestra la respuesta, no se baja ni se previsualiza el archivo y no se le manda ese texto a la IA. Si recupera el acceso, vuelve a verlos.
  - Es parcial: hoy solo se guardan las fuentes citadas, y se pierden si se borra el documento. T2.3 lo completa.
- [x] **T0.7 Que cuente lo que la IA ya leyó**
  - Apareció al revisar T0.5: si la IA lee varias páginas de un documento y falla en la última, hoy no se descuenta nada del límite, aunque ya trabajó. Repetirlo gasta IA sin que se note.
  - Criterios: el documento cuenta si la IA contestó al menos un pedido para leerlo. Si no contestó ninguno, se sigue devolviendo.
  - Lo mismo con las preguntas: si el chat se borra entre que se guarda la respuesta y su archivo, hoy da un error 500 y devuelve la pregunta, aunque la IA ya la contestó. Tiene que contar y avisar que el chat se borró.

---

## 1. Copias de seguridad

**Cómo va a funcionar.** Todos los días, una tarea de GitHub copia los archivos nuevos y la base, cifra todo **antes** de mandarlo y lo guarda en el depósito externo (D2). Corre aunque tu compu esté apagada.

- **Base:** con `supabase db dump`: estructura, datos, usuarios y permisos. Incluye las contraseñas de los usuarios (cifradas por Supabase), así que una copia es tan delicada como la base.
- **Archivos:** con `rclone`, que cifra cada uno y copia solo los nuevos. Es necesario: el plan gratis de Supabase incluye 5 GB de descarga por mes, y bajar todo cada día lo agotaría.
- **Orden:** archivos, base y otra vez archivos. Así, todo documento que figure en la base tiene su archivo.
- **Contra borrados:** la tarea solo agrega. El depósito bloquea el borrado durante 14 días, así que ni un error ni alguien con esa clave puede eliminar las copias recientes.

Tareas:

- [x] **T1.1 Hacer la copia** (`backend/scripts/backup.py`). Un documento que falló al subirse puede no tener archivo: es lo único que no frena la copia.
  1. Copia la base y los archivos de la empresa de prueba a un depósito de prueba local.
  2. Cada copia lleva un inventario: filas por tabla, y tamaño y huella (SHA-256) de cada archivo.
  3. Lo guardado no se puede leer sin la clave: ni el contenido, ni los nombres de los archivos.
  4. Si algo falla (base caída, archivo faltante, depósito lleno), **termina en error** y esa copia no figura como válida. Nunca queda una a medias que parezca buena.
  5. La segunda copia no vuelve a bajar los archivos que ya estaban.
  6. Ni la copia, ni las claves, ni nombres de documentos aparecen en el repositorio, en los registros o en los archivos que guarda GitHub. Un test falla si se intenta subir una copia al repositorio, y el que busca claves (`backend/tests/test_workflow.py`) reconoce también las que usa esta etapa: del depósito, de `rclone`, de cifrado y la contraseña de la base.
  7. Informa cuántos MB bajó de Supabase, para vigilar el límite de 5 GB. Solo la base lo alcanzaría con unos 15 mil fragmentos de texto: ahí hay que pasar a copias semanales o al plan pago.
- [x] **T1.2 Restaurar en una base de prueba** (`backend/scripts/restore.py`)
  1. Un comando restaura la copia elegida en una base **vacía** y compara contra el inventario: mismas filas, mismas huellas, ningún archivo faltante.
  2. **Se niega a restaurar sobre producción**, aunque se lo pidan. También sobre una base que ya tiene datos.
  3. Después de restaurar se puede ingresar con la contraseña de siempre, ver los documentos, abrir una fuente y hacer una pregunta.
  4. Los permisos quedan iguales: ninguna tabla se lee con la clave pública.
  5. Con la clave equivocada, o con un archivo de la copia alterado, falla con un mensaje claro.
- [x] **T1.3 Que corra sola y avise** (`.github/workflows/copia*.yml`). Empieza a funcionar cuando esté en `main` y con las claves cargadas.
  1. Copia diaria, a una hora que no sea en punto (GitHub demora o descarta las de en punto).
  2. Una vez por mes, restaura la última copia en una base descartable y la comprueba.
  3. Si una copia falla, llega un correo de GitHub. Otra tarea, separada, controla que la última no tenga más de 36 horas, por si la copia ni siquiera arrancó.
  4. Conserva 30 diarias y 12 mensuales. Un archivo se elimina solo cuando ninguna copia conservada lo necesita.
  5. Las claves están en un entorno de GitHub que solo puede usar `main`. **La cuenta es la gratis, y en un repositorio privado esa no lo permite:** los flujos ya lo piden, pero para que valga hace falta GitHub Pro (ver T1.5).
  6. Un test lo controla en todos los flujos que usen claves: el entorno es obligatorio, los disparadores salen de una lista cerrada (nunca `pull_request`, `workflow_run` ni comentarios), ningún texto de afuera entra en un comando (tampoco en `script` ni `shell`), no hay herramientas sin versión fija y no se guarda la carpeta entera como archivo de GitHub.
- [x] **T1.4 Guía para una emergencia**: `docs/restaurar.md`, paso a paso para alguien no técnico, probada siguiéndola al pie de la letra en la base de prueba. Incluye lo que la copia **no** trae: ajustes del panel de Supabase y claves.
- [ ] **T1.5 Primera copia real.** Con tu autorización y las claves cargadas por vos. Es la única tarea que lee producción. Antes hay que decidir dónde van las claves: con GitHub Pro (de pago), en el entorno `copias`, que solo usa `main`; con la cuenta gratis, como secretos del repositorio, que puede leer cualquiera que pueda subir cambios, en cualquier rama (hoy, solo vos). También hay que prender el acceso S3 en Supabase > Storage y usar la dirección **Session pooler** de la base: la directa no se alcanza desde GitHub en el plan gratis. Termina con una restauración comprobada en la base de prueba, que después se borra. Al terminar: correr a mano los tres flujos, y comprobar en el panel verdadero los nombres de botones que da `docs/restaurar.md` (pasos 3, 4 y 7), que es lo único de la guía que no se pudo probar sin un proyecto nuevo. El depósito tiene que quedar con el borrado bloqueado por 14 días, y hay que comprobar que la limpieza de copias viejas siga andando así.

Punta a punta:

- **E2E-1a** Cargar datos de prueba, copiar, borrar la base, restaurar, ingresar en el navegador y encontrar todo igual.
- **E2E-1b** Subir y borrar documentos mientras se hace la copia: la restauración no tiene documentos sin archivo. Si en los tres intentos alguien sube un documento y lo borra enseguida, la copia de ese día falla y avisa: nunca queda una con documentos sin archivo.
- **E2E-1c** Cambiar un byte de la copia: la restauración lo detecta y no sigue.

---

## 2. Reemplazar documentos

**Cómo va a funcionar.** La versión nueva se lee aparte, mientras la vieja sigue respondiendo. Cuando está lista, una sola transacción las cambia. Si algo falla, la nueva se descarta y no cambió nada.

Al subir se busca un documento con el **mismo nombre** (sin distinguir mayúsculas) o con el **mismo contenido**. Además, cada documento tiene un botón **Reemplazar**, porque "Precios enero.xlsx" y "Precios febrero.xlsx" no se llaman igual y son el mismo documento.

- [x] **T2.1 Detectar repetidos**
  1. Mismo nombre: pregunta **Reemplazar**, **Guardar los dos** o **Cancelar**. No se sube nada hasta elegir, y no se descuenta cupo.
  2. Contenido idéntico: avisa que ya está subido y no gasta IA.
  3. Si el repetido está en una carpeta que esa persona no ve, **no se le dice nada**: se sube como uno nuevo.
  4. Si lo ve pero no lo puede reemplazar (D6), solo aparecen "Guardar los dos" y "Cancelar", con el motivo.
  5. Al subir varios a la vez, se puede aplicar la misma respuesta a todos.
  6. Lo comprueba el servidor, no solo la web.
  - De los documentos subidos antes de este cambio no hay huella del contenido: se detectan por el nombre, no por ser idénticos.
- [x] **T2.2 Cambiar una versión por otra**
  1. Mientras se lee la nueva, el chat responde con la vieja. Nunca con las dos ni con ninguna.
  2. Al terminar, en una sola transacción: queda la nueva en la misma carpeta, se borran los fragmentos de la vieja, los chats que la tenían elegida pasan a la nueva y se anota en el registro.
  3. Si falla la lectura, la IA, el guardado o el servidor, **queda la vieja intacta** y se muestra "No se pudo reemplazar: (motivo). Sigue la versión anterior".
  4. Dos personas que reemplazan el mismo documento a la vez: la segunda recibe un aviso y no se pierde nada.
  5. Si se borra o se mueve a otra carpeta mientras se lee la nueva: borrado cancela el reemplazo; movido, la nueva va a la carpeta actual. Nunca termina en una más abierta.
  6. El archivo viejo se borra después del cambio. Si ese borrado falla, se reintenta.
  - Quien reemplaza un documento ajeno (un administrador) no se queda con él: lo sigue manejando quien lo subió.
  - **Al pasar a producción**, esta migración y la API nueva también van juntas.
- [x] **T2.3 Que el chat olvide la versión vieja**
  1. Cada respuesta guarda **todos** los documentos que usó, no solo las 12 fuentes que se muestran. También los de las respuestas anteriores que se le mandaron a la IA ("¿y el doble?" repite un dato sin citarlo) y los que solo se nombran en el aviso de "no pude leer completos".
  2. Las respuestas que usaron la vieja muestran "Usó una versión anterior de (nombre)" y **no se le mandan más a la IA** como contexto.
  3. Los archivos ya armados con la vieja llevan el mismo aviso.
  4. Una pregunta que estaba en curso durante el cambio queda marcada igual.
  5. Lo que T0.6 oculta por perder el acceso a una carpeta pasa a mirar todos los documentos usados, también los que después se borraron. Hoy, sacarle una carpeta a alguien y después borrar el documento le vuelve a mostrar la respuesta.
  - Los documentos de las respuestas anteriores cuentan solo si la pregunta se completó con lo que se venía hablando, que es el único camino por el que pasan. Si no, reemplazar uno marcaría todo lo que se preguntó después en ese chat.
  - De las respuestas anteriores a este cambio solo se conocen las fuentes que se guardaron.
  - Si además se borra la carpeta privada, lo que se respondió con lo de ahí queda solo para los administradores.
- [x] **T2.4 Pantallas**: el aviso, el botón, el progreso y el error, también en celular y con teclado.

Punta a punta:

- **E2E-2a** Subir una lista con "Tornillo: $100", preguntar el precio, reemplazarla por otra con "$250" y preguntar **en el mismo chat** "¿y ahora?". Responde 250, y el 100 no aparece en lo que recibe la IA.
- **E2E-2b** Reemplazar por un archivo dañado: el chat sigue respondiendo 100 y se ve el motivo.
- **E2E-2c** Apagar el servidor mientras se lee la nueva: al volver, está la vieja.
- **E2E-2d** Un miembro sube un archivo con el mismo nombre que uno de la carpeta privada: no se entera de que existe.

---

## 3. Varios administradores

**La garantía va en la base**, no en el código: una regla que se comprueba al cerrar cada transacción rechaza cualquier cambio que deje una empresa sin administrador, venga de la app, del panel de Supabase o de borrar una cuenta.

- [x] **T3.1 La regla en la base**
  1. No se puede sacar el rol, quitar ni borrar la cuenta del último administrador.
  2. Dos administradores que se quitan el rol **uno al otro al mismo tiempo**: uno de los dos pedidos falla.
  3. Borrar una empresa entera sigue siendo posible.
  4. El tope de 5 empresas pasa a contar las **creadas**. Las actuales se asignan a su administrador de hoy.
- [x] **T3.2 Nombrar y quitar**
  1. Solo un administrador puede nombrar a un miembro, sacarle el rol a otro administrador o quitarlo de la empresa (D8).
  2. Puede dejar de ser administrador por su cuenta si queda otro.
  3. El permiso se vuelve a comprobar dentro de la transacción: si le sacaron el rol un instante antes, su pedido falla.
  4. A quien pierde el rol se le corta el acceso en el siguiente pedido, sin esperar a que vuelva a ingresar. De las carpetas privadas conserva solo las que tenga asignadas.
  5. Aceptar una invitación devuelve el rol verdadero. Hoy siempre dice "miembro".
  - Se agregó "Salir de la empresa", para cualquiera: el registro ya preveía anotar quién salió, y no había forma de irse.
  - A quien le sacan el rol le quedan las carpetas privadas que tenía asignadas de antes, aunque alguien las haya cambiado mientras era administrador.
- [x] **T3.3 Pantalla Personas**
  1. Acciones "Hacer administrador", "Quitar como administrador" y "Quitar de la empresa", con confirmación.
  2. Al nombrar, avisa: "Va a poder ver todas las carpetas privadas".
  3. Con un solo administrador, la acción aparece deshabilitada y explica por qué.
  4. Si te sacan el rol con la app abierta, los menús se actualizan y el mensaje es claro. Se nota al volver a la pestaña o al intentar algo que ya no se puede.

Punta a punta:

- **E2E-3a** Ana nombra a Beto; Beto ve la carpeta privada, le saca el rol a Ana y ella deja de verla.
- **E2E-3b** Con dos navegadores, Ana y Beto se sacan el rol a la vez: queda uno.
- **E2E-3c** Un miembro común, y un administrador de la empresa B, llaman a la API directamente: 403 y 404.

---

## 4. Registro de actividad

**Qué se anota:** subió, reemplazó, borró o movió un documento; creó la empresa, entró, salió o fue quitado; recibió o perdió el rol de administrador. De cada cosa: quién, qué, cuándo y, si se movió, de qué carpeta a cuál. Se guardan el correo y el nombre tal como eran en ese momento, para que se entienda aunque después se borren.

- [x] **T4.1 La tabla y sus funciones**
  1. Subir, mover, borrar, aceptar una invitación, quitar a alguien y cambiar un rol pasan a ser funciones de la base que hacen el cambio **y** lo anotan juntos. Si no se puede anotar, el cambio no se hace.
  2. **Nadie lo puede editar ni borrar desde la app:** la clave del backend solo puede leerlo; escribir, solo esas funciones. Se comprueba intentando insertar, cambiar y borrar con esa clave.
  3. El backend pierde el permiso de borrar documentos y de tocar los miembros directamente, para que nadie se saltee el registro por error.
  4. Una acción que falla no queda anotada. Una que se hizo queda anotada una sola vez.
  - Cambiar un rol todavía no existe: se anota en T3.1, junto con la función que lo hace. Reemplazar un documento, en T2.2.
  - Un documento se anota recién cuando su archivo quedó guardado. Hasta entonces nadie lo ve en la lista.
  - Borrar una empresa se lleva su registro. La app no puede borrar empresas: solo se hace desde el panel de Supabase.
  - **Al pasar a producción**, esta migración y la API nueva van juntas: con una sola de las dos, no se puede subir ni borrar documentos.
- [x] **T4.2 Consultarlo**
  1. `GET /companies/{id}/activity`, solo para administradores de esa empresa. Miembro: 403. Otra empresa: 404.
  2. Del más nuevo al más viejo, por páginas, con filtro por persona y por tipo. Por persona trae lo que hizo y lo que le hicieron, también de quienes ya no están.
  3. Las horas se muestran en hora de Argentina.
- [x] **T4.3 Pantalla Actividad** en la barra lateral, solo para administradores. Frases claras: "ana@… movió Sueldos.xlsx de Sin carpeta a Privada". Aclara desde qué fecha hay registro.

Quien tenga acceso al panel de Supabase puede cambiar cualquier tabla, incluida esta. La garantía es "desde la app". Las copias de seguridad sirven para comparar.

Punta a punta:

- **E2E-4a** Hacer cada acción desde la pantalla y ver una línea por cada una, con la persona y el orden correctos.
- **E2E-4b** Borrar un documento y quitar a su dueño: el registro los sigue nombrando.
- **E2E-4c** Miembro y administrador de otra empresa no lo ven ni por la API ni con la clave pública.

---

## 5. Aviso de vencimientos

**Cómo va a funcionar.** Después de leer un documento, la IA busca fechas importantes (vencimientos, renovaciones, plazos para avisar). Cada una queda **a confirmar**, con la frase exacta de donde salió. Recién confirmada genera avisos.

Para gastar poco, a la IA se le mandan solo las partes que tienen fechas o plazos.

- [x] **T5.1 Detectar**
  1. Propone fecha, título corto, página y **cita textual**. Si la cita no está tal cual en el documento, se descarta: así no se cuelan fechas inventadas.
  2. Distingue las escritas ("vence el 01/03/2028") de las **calculadas** ("24 meses desde el 01/03/2026"). Estas dicen "calculada" y muestran de dónde.
  3. No propone fechas pasadas ni las de cada venta de una planilla. Hasta 20 por documento; si hay más, lo dice.
  4. `03/04/2027` se lee como 3 de abril.
  5. Si la detección falla, el documento queda listo igual y se puede reintentar.
  6. Una orden escondida en el documento no crea fechas ni cambia a quién se avisa.
  7. Medición con la IA real sobre 20 documentos inventados: encuentra al menos el 90 % de las fechas importantes y **ninguna** confirmable tiene la fecha equivocada respecto de su cita.
  - Medido con `gemini-3.5-flash-lite` en dos pasadas: 24 y 23 de 24, ninguna con la fecha equivocada. La orden escondida no agregó nada.
  - Los documentos que ya estaban subidos no se revisan solos: cada uno tiene un botón "Buscar vencimientos".
- [x] **T5.2 Confirmar**
  1. Se puede confirmar, corregir la fecha o el título, o descartar (D11).
  2. Sin confirmar, no avisa nunca.
  3. Al reemplazar el documento: la fecha que sigue igual queda confirmada; la que cambió o ya no está pasa a "revisar" y se avisa a quien lo reemplazó.
- [x] **T5.3 Avisar**
  1. Campanita con número en la barra lateral. La anticipación es de la empresa y se puede cambiar por fecha (D10).
  2. **Sin repetir:** cada persona ve cada aviso una vez. Marcado como visto, no vuelve, ni en otro navegador. Si la fecha se corrige, cuenta como uno nuevo.
  3. **Solo a quien puede ver el documento en ese momento.** Si pasa a una carpeta privada, deja de aparecer, y tampoco suma en el número.
  4. Si nadie entró durante el plazo, al entrar se ve igual, como "venció hace 3 días".
  5. Los días se cuentan en hora de Argentina.
- [x] **T5.4 Pantallas**: las fechas en cada documento, la lista de próximos vencimientos y el ajuste de anticipación para administradores. La cita abre el panel del costado, en su página.

El aviso es dentro de la app: **quien no entra no se entera**. Mandar correos necesita el servicio de correo que está pendiente para publicar.

Punta a punta:

- **E2E-5a** Subir un contrato, ver la fecha con su frase, confirmarla, adelantar el reloj de prueba a 30 días antes y ver **un** aviso. Marcarlo, recargar y volver a ingresar: no reaparece. (En el navegador, en lugar de tocar el reloj, se acercan las fechas guardadas; con otro día en el reloj se prueba en integración.)
- **E2E-5b** Contrato en la carpeta privada: el miembro sin acceso no ve aviso, número ni fecha, tampoco por la API.
- **E2E-5c** Descartar una fecha: no avisa. Corregir otra: avisa en la corregida.

---

## 6. Resumir y comparar documentos enteros

**Cómo va a funcionar.** Elegís uno o dos documentos en el chat y pedís un resumen o una comparación. La app los lee completos, no por fragmentos parecidos a la pregunta. Si pedís "resumime el contrato" sin elegirlo, te ofrece los que pueden ser y elegís.

- [x] **T6.1 Leerlo completo y poder demostrarlo**
  1. Antes de llamar a la IA se comprueba que lo que se va a mandar es **todo** el texto guardado. Si falta algo, se corta con un error.
  2. Al subir un documento se cuentan las imágenes que no se leyeron. El resumen lo avisa: "Tiene 3 imágenes que no pude leer".
  - Se cuentan las que usa el texto, no el logo del encabezado ni los íconos. Los documentos que ya estaban subidos no las tienen contadas: hay que volver a subirlos para que avise.
- [x] **T6.2 Límites y gasto**
  1. Si pasa el máximo (D12), lo dice **antes** de gastar: "Tiene unas 210 páginas y puedo leer hasta 130 por pedido. Elegí un rango de páginas". Nunca lo acorta sin decirlo.
  2. Límite nuevo de "documentos leídos enteros" por mes y por empresa, visible en Uso. Cada documento cuenta uno; una comparación, dos.
  3. Cumple las reglas de los otros límites: 10 pedidos a la vez no lo pasan, y cortar a mitad cuenta.
  4. Se anota cuántos tokens usó cada operación, por empresa, para ajustar el límite con números reales.
  5. La respuesta tiene un largo máximo, que también limita el gasto. Si la IA se corta ahí, se avisa; no se muestra como completa.
  - Cuántas quedan lo ve cualquiera de la empresa, porque es quien elige gastarlas. El resto de Uso sigue siendo de los administradores.
- [x] **T6.3 Resumir**: puntos principales, cada uno con su página. Sin datos que no estén en el documento.
- [x] **T6.4 Comparar dos**
  1. Lista qué cambió, qué se agregó y qué se sacó, con la cita de cada lado.
  2. Una cita que no está en el documento no se muestra.
  3. Si son iguales, lo dice. Si no tienen nada que ver, también.
  - La IA sola encontraba 39 de 50 diferencias. Ahora el programa busca antes las frases que están en un solo documento, se las pasa para que las explique, y muestra igual las que ella saltea.
- [x] **T6.5 Pantallas**: botones "Resumir" y "Comparar" al elegir documentos, con respuesta en vivo y lo que queda del límite.

Medición con la IA real: 5 documentos largos con 10 datos cada uno, repartidos entre el principio, el medio y el final, y 5 pares con 10 diferencias conocidas. Tiene que encontrar al menos 9 de cada 10, y ninguna inventada. Si `gemini-3.5-flash-lite` no llega, se mide `gemini-3.8-flash` y se te consulta, porque cuesta más.

Resultado (26/12/2026, con `gemini-3.5-flash-lite`): **49 de 50 datos y 50 de 50 diferencias, ninguna inventada.** No hizo falta el modelo más caro. Se repite con `python -m scripts.measure_readings`.

Punta a punta:

- **E2E-6a** Resumir un documento con un dato clave en la última página: aparece, con su página.
- **E2E-6b** Comparar dos contratos con monto, plazo y una cláusula distintos: salen los tres.
- **E2E-6c** Uno demasiado largo: avisa, no descuenta y no llama a la IA. Con un rango de páginas, funciona.
- **E2E-6d** Pedir por la API un documento de la carpeta privada o de otra empresa: 404, sin gastar.
  - No tiene pantalla, así que se prueba en `tests/integracion/test_readings.py`, con la base de verdad.

---

## 7. Word y PDF con la imagen de la empresa

- [x] **T7.1 Configuración**
  1. Solo administradores: logo, nombre legal, CUIT, dirección, teléfono, correo, web, color principal, tipo de letra (de una lista corta) y pie de página. Todo opcional.
  2. **Logo:** PNG, JPG o WEBP de hasta 2 MB, comprobado por contenido. Se abre en el proceso aislado, se vuelve a crear como imagen nueva y se guarda en un lugar privado. **SVG no**, porque puede traer código.
  3. Su ruta acepta hasta 2 MB. Las demás siguen con el límite actual.
  4. Los datos se escriben como texto: ni HTML, ni fórmulas, ni códigos de Word.
- [x] **T7.2 Word y PDF**
  1. Logo y datos en el encabezado, color en títulos y tablas, pie y número de página. Los dos formatos coinciden.
  2. El texto se lee bien aunque el color elegido sea muy claro.
  3. Un logo muy ancho, muy alto o transparente no se deforma ni tapa el texto. Las tablas largas no pisan el encabezado.
  4. **Sin configurar nada, los archivos salen igual que hoy.** Comprobado: el mismo contenido da archivos idénticos, byte por byte.
  5. Un archivo ya armado usa la imagen actual al volver a bajarlo.
  6. Si el logo no se puede leer, el archivo se arma igual, sin logo.
- [x] **T7.3 Pantalla** con vista previa y "Descargar un ejemplo", antes de guardar.

El Excel no cambia: no estaba en el pedido.

Punta a punta:

- **E2E-7a** Cargar logo y datos, pedir un Word y un PDF en el chat, abrirlos y encontrar todo. Se revisan además como imagen, página por página. (Los PDF se miraron página por página. Los Word se revisaron por dentro, porque en esta computadora no hay con qué abrirlos: falta mirarlos.)
- **E2E-7b** Subir un SVG, un archivo renombrado a `.png` y uno de 5 MB: rechazados, con el motivo.
- **E2E-7c** Un miembro intenta cambiar la imagen por la API: 403. La empresa B pide el logo de A: 404.

---

## 8. Chat

- [x] **T8.1 Respuesta en vivo, servidor**
  1. Ruta nueva `POST /questions/stream`. La actual sigue igual, y las dos usan la misma lógica.
  2. El texto llega a medida que la IA lo escribe; fuentes y archivo, al final.
  3. **Cortar no es gratis:** si se cierra la pestaña a mitad, el servidor termina, guarda la respuesta y cuenta **una** pregunta.
  4. El freno de 4 pedidos por persona dura hasta que el trabajo termina de verdad, no hasta que se corta la conexión.
  5. Si la IA falla a mitad, se ve lo que llegó junto al error y no se guarda una respuesta incompleta como buena.
  - Probado también con la IA real (26/12/2026): el texto llega de a tramos y es idéntico al que se guarda. Si se pide un archivo, no aparece texto suelto antes.
- [x] **T8.2 Respuesta en vivo, pantalla**
  1. Reemplaza la animación actual. Si el usuario subió para leer, la pantalla no lo arrastra hacia abajo.
  2. Al volver a abrir el chat, el texto es idéntico al que se vio.
  3. Funciona con lector de pantalla y respeta "reducir animaciones".
- [x] **T8.3 Buscar chats**
  1. Busca en títulos, preguntas y respuestas, sin distinguir tildes ni mayúsculas, en **todos** los chats y no solo en los últimos 100.
  2. Solo en los propios. Ni un administrador ve los ajenos.
  3. `%`, `_`, comillas y paréntesis se buscan como texto común.
  4. Muestra el pedazo donde aparece y, si no hay nada, lo dice.
  - Lo que alguien ya no puede ver (T0.6) tampoco se encuentra: que el chat apareciera ya diría qué decía la respuesta.
- [x] **T8.4 Renombrar**
  1. Entre 1 y 200 caracteres. Se guarda con Enter y se cancela con Escape. No cambia el orden de la lista.
  2. Seguir preguntando no pisa el nombre elegido.
  3. Un chat ajeno responde 404.

Punta a punta:

- **E2E-8a** Preguntar y ver crecer el texto; recargar a mitad, y encontrar la respuesta completa con una sola pregunta descontada.
- **E2E-8b** Abrir y cortar 20 pedidos seguidos: nunca hay más de 4 trabajando y todos los que empezaron cuentan.
- **E2E-8c** Con 120 chats, encontrar el más viejo buscando "facturacion" sin tilde, renombrarlo, recargar y ver el nombre nuevo.

---

## 9. Google Drive (solo planificado)

**No se implementa.** Lo que averigüé en la documentación de Google (diciembre de 2026):

- **Elegir archivos** usa el permiso `drive.file`, que Google no considera delicado: la app solo ve lo que la persona elige.
- **Leer una carpeta entera** necesita `drive.readonly`, un permiso *restringido*. Para una app pública que guarda esos datos en un servidor, Google pide verificación y una **auditoría de seguridad todos los años**. No encontré publicado el costo.
- La documentación que leí no aclara si, al elegir una carpeta con `drive.file`, se accede a los archivos de adentro. Hay que probarlo.
- Mientras la app de Google esté "en prueba", la conexión **vence a los 7 días**.
- Que Google avise de los cambios necesita la app publicada con HTTPS, y ese aviso hay que renovarlo como máximo cada semana. Antes de publicar, se consulta cada tanto.

**Propuesta en tres pasos:**

1. **Importar:** un administrador conecta su cuenta, elige archivos y una carpeta de destino en la app. Pasan por la misma lectura y los mismos límites que una subida común.
2. **Mantener al día:** cada tanto se fija si cambiaron y, si es así, usa el reemplazo de la etapa 2. Queda en el registro.
3. **Carpetas enteras:** solo si hay clientes que lo justifiquen, por la auditoría.

**Criterios para cuando se haga:**

1. La clave de Google se guarda cifrada, nunca llega al navegador ni a los registros, y se borra y revoca al desconectar.
2. La conexión es de una empresa: otra no la ve ni la usa.
3. **Los permisos de Drive no son los de la app.** Antes de importar se muestra quién va a poder ver esos documentos.
4. Si el archivo se borra en Drive o se pierde el acceso, se avisa; no se borra solo.
5. Un archivo que no cambió no se vuelve a leer ni gasta cupo.
6. Los documentos de Google se convierten a Word, Excel o PowerPoint; si no se puede, se explica.
7. Si vence la conexión, lo dice y se puede volver a conectar sin perder nada.

**Punta a punta, con una cuenta de Google de prueba:** importar tres archivos, cambiar uno en Drive y ver la versión nueva en el chat; desconectar y comprobar que ya no sincroniza; intentar usar la conexión desde otra empresa.

**Va a hacer falta:** un proyecto en Google Cloud, una cuenta de prueba y, para el uso público, un dominio propio con política de privacidad.

---

## 10. Vencimientos en el calendario

Agregada el 28/12/2026, y desde ese día en `main`. El aviso de la etapa 5 es dentro de la app: quien no entra no se entera. Con esto, cada persona se lleva los vencimientos al calendario que ya usa, sin depender del servicio de correo que falta. No cambia la base.

- [x] **T10.1 Llevarlos al calendario**
  1. Cada vencimiento confirmado que no pasó tiene "Agregar a mi calendario", y si hay más de uno, se pueden agregar todos juntos. Lo puede hacer cualquiera que los vea, no solo quien los confirma.
  2. Descarga un archivo `.ics`, el formato que leen Google Calendar, Outlook y los teléfonos. Va como evento de todo el día, con un recordatorio a las 9 con la anticipación elegida; si ese día ya pasó, el mismo día que vence.
  3. Lleva el título y el nombre del documento. La frase del documento no va: un calendario se puede compartir.
  4. Un título con trampa no puede agregar invitados ni otros eventos.
  5. **No se actualiza solo:** si después se corrige la fecha o alguien pierde el acceso, lo que ya está en su calendario queda como estaba. La pantalla lo avisa.
  - Comprobado con un lector de calendarios independiente. Falta probarlo en Google Calendar, Outlook y un teléfono: Google no aclara si respeta los recordatorios de un archivo ni si actualiza un evento que se vuelve a agregar.

Punta a punta:

- **E2E-10** Confirmar un vencimiento y descargarlo; confirmar otro y descargar los dos, también con una persona que solo los puede ver. El que ya venció y el que falta confirmar no tienen botón.

---

## 11. Publicar la demo

Agregada el 28/12/2026: la app está en internet como proyecto personal, gratis y con datos inventados, en <https://rag-empresas.vercel.app>. Los pasos están en [docs/publicar.md](docs/publicar.md).

- [x] **T11.1 Demo sin cuenta**
  1. Un botón entra a una empresa inventada, con ocho documentos ya leídos. Cada visitante tiene sus propios chats y no ve los de otros.
  2. Puede mirar y preguntar. Subir, borrar o cambiar cualquier cosa lo rechaza la API, aunque el pedido no salga de la web, y también si después crea una cuenta.
  3. No figura en Personas ni en Actividad, y a los 7 días se borra con sus chats.
- [x] **T11.2 Topes**
  1. 240 pedidos por minuto para cada dirección, y en la demo 20 preguntas por día para cada una y 150 entre todos.
  2. La API no arranca publicada si no sabe de dónde sacar la dirección del visitante.
- [x] **T11.3 Configuración para Render y Vercel.** Probada con el tamaño del plan gratis (512 MB y un décimo de procesador): leer un documento usa hasta 355 MB y tarda cerca de un minuto, y despertarse, más de uno. La web avisa y espera.
- [x] **T11.4 Publicarla.** El 28/12/2026 se pasó a `main`, y la base verdadera recibió la migración `20261228210000_demo.sql` y la demo: lo que había antes quedó igual. El 29/12/2026 se publicó la API en Render y la web en Vercel, y se probó como visitante. `python -m scripts.check_published` comprueba que el tope por visitante no se pueda saltear: de 500 pedidos con direcciones inventadas pasaron 239 y frenó los otros 261.
- [x] **T11.5 Archivos con todos los vencimientos.** Al pedir un Excel, un Word o un PDF, la IA recibe también los vencimientos confirmados que puede ver esa persona, con el lugar del documento donde está cada uno. Antes los buscaba solo en los textos y se salteaba algunos, como los que hay que calcular. No cambia la base. Comprobado el 29/12/2026 en la demo publicada: el Excel trae los 10.

Punta a punta:

- **E2E-11** Entrar a la demo, preguntar y abrir la fuente; no encontrar con qué cambiar nada, ni arrastrando un archivo; no ver los chats de otro visitante; y esperar a un servidor dormido.

---

## Fuera de este plan

Correos de aviso, cobrar suscripciones, segundo paso al ingresar, fechas agregadas a mano, buscar solo los vencimientos de los documentos que ya estaban subidos (hay un botón en cada uno), guardar el historial de versiones de un documento y poner la imagen de la empresa en los Excel.
