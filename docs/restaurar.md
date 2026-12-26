# Restaurar una copia de seguridad

Qué hacer si se perdieron los datos: se borró algo importante, el proyecto de Supabase ya no está o alguien lo dañó. Lleva alrededor de una hora. Si algo no sale como dice acá, no sigas: buscalo en [Si algo sale mal](#si-algo-sale-mal).

**No borres ni toques el proyecto dañado.** La copia se restaura en uno nuevo, y del viejo quizás se pueda rescatar algo.

**Qué se recupera:** las empresas, las personas con su contraseña de siempre, las carpetas y sus permisos, los documentos y los chats, como estaban en la última copia. Lo que se hizo después, se pierde: puede ser hasta un día.

## Qué tenés que tener a mano

1. La **clave de cifrado** de las copias (`BACKUP_PASSWORD`). Sin ella las copias no se pueden abrir, y nadie la puede recuperar.
2. Los cuatro datos del **depósito** donde están las copias: dirección, nombre, y las dos partes de la clave.
3. Tu usuario de **Supabase**.
4. Una computadora con el proyecto instalado y **Docker Desktop** abierto. Si es una nueva, seguí antes [Instalar](../README.md#instalar) en el README.

Los comandos se escriben en PowerShell, desde la carpeta `backend` del proyecto.

## Paso 1. Cargar los datos del depósito

Creá el archivo donde van las claves:

```powershell
notepad .env.restaurar
```

El Bloc de notas pregunta si querés crearlo: decile que sí. Pegá esto y completá, después de cada `=` y sin comillas ni espacios, los datos del depósito. Los de Supabase se completan en el paso 4.

```ini
# El depósito donde están las copias.
BACKUP_STORE_ENDPOINT=
BACKUP_STORE_BUCKET=
BACKUP_STORE_KEY_ID=
BACKUP_STORE_SECRET=
BACKUP_PASSWORD=
# El proyecto nuevo de Supabase.
RESTORE_DATABASE_URL=
RESTORE_FILES_ENDPOINT=
RESTORE_FILES_REGION=
RESTORE_FILES_KEY_ID=
RESTORE_FILES_SECRET=
```

Guardalo y cerralo. Este archivo nunca se sube a GitHub.

## Paso 2. Comprobar que la copia sirve

```powershell
.\.venv\Scripts\python -m scripts.restore --probar
```

Restaura la última copia en esta computadora, la compara y la borra. Tarda unos minutos, puede mostrar algunas líneas en inglés, y tiene que aparecer una como esta:

```text
Copia 2026-12-26T063700Z restaurada y comprobada: 955 filas de 50 tablas, y 26 archivos.
```

La fecha es de cuándo es la copia, en hora de Greenwich: en Argentina son tres horas menos.

**Si necesitás una anterior** (por ejemplo, porque lo que buscás ya estaba borrado en la última), escribí la fecha en el comando. Con una que no existe, contesta cuáles son las últimas:

```powershell
.\.venv\Scripts\python -m scripts.restore 2026-01-01 --probar
```

## Paso 3. Crear el proyecto nuevo

En [supabase.com/dashboard](https://supabase.com/dashboard), **New project**. Elegí la misma región que el anterior, y guardá la contraseña de la base que te muestra: la vas a usar enseguida. Esperá a que termine de crearse y no le agregues nada: solo se puede restaurar en un proyecto vacío.

## Paso 4. Cargar los datos del proyecto nuevo

Volvé a abrir el archivo (`notepad .env.restaurar`) y completá:

| Dato | De dónde sale |
| --- | --- |
| `RESTORE_DATABASE_URL` | Botón **Connect**, arriba. Copiá la dirección que dice **Session pooler** y cambiá `[YOUR-PASSWORD]` por la contraseña de la base. Si la contraseña tiene símbolos, generá otra que tenga solo letras y números, en Database > Settings |
| `RESTORE_FILES_ENDPOINT` y `RESTORE_FILES_REGION` | **Storage > S3**. Prendé la conexión S3 y copiá **Endpoint** y **Region** |
| `RESTORE_FILES_KEY_ID` y `RESTORE_FILES_SECRET` | En esa misma página, **New access key**. La segunda se muestra una sola vez |

## Paso 5. Restaurar

```powershell
.\.venv\Scripts\python -m scripts.restore
```

Si elegiste una fecha en el paso 2, agregala al final. Tiene que decir `restaurada y comprobada`, igual que antes.

## Paso 6. Conectar la app

1. En `backend\.env`, cambiá `SUPABASE_URL` y `SUPABASE_SECRET_KEY` por los del proyecto nuevo.
2. En `frontend\.env.local`, cambiá `NEXT_PUBLIC_SUPABASE_URL` y `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.
3. En `backend\app\config.py`, cambiá el código que dice `PRODUCTION_PROJECT` por el del proyecto nuevo: es la parte de su dirección que va antes de `.supabase.co`. De eso depende que las pruebas nunca toquen los datos verdaderos.

Las direcciones y las claves están en **Project Settings > API Keys** y en el botón **Connect**.

## Paso 7. Volver a poner los ajustes de Supabase

Esto no viene en la copia. En el panel del proyecto nuevo:

- **Authentication > URL Configuration:** en Site URL, la dirección de la web. En Redirect URLs, esa misma dirección, y otra vez con `/**` al final. Sin esto no funcionan los enlaces para confirmar el correo ni para recuperar la contraseña.
- **Authentication > Sign In / Providers > Email:** al menos 8 caracteres, con letras y números, y la confirmación del correo prendida.
- **Correo:** si usabas un servicio propio para mandarlos, cargalo de nuevo.

## Paso 8. Comprobar

Prendé la app e ingresá con tu usuario de siempre. Después:

1. ¿Están todos los documentos y las carpetas?
2. Abrí un chat viejo y tocá una de sus fuentes.
3. Hacé una pregunta nueva.
4. Pedile a alguien que no sea administrador que confirme que no ve las carpetas privadas.

Todos tienen que volver a ingresar, con la misma contraseña.

## Paso 9. Cerrar

1. Borrá el archivo con las claves: `Remove-Item .env.restaurar`
2. En GitHub, cambiá las cinco claves que empiezan con `BACKUP_SOURCE_` por las del proyecto nuevo. **Hasta que lo hagas, las copias siguen siendo del proyecto viejo, o fallan.** Después entrá a Actions > Copia de seguridad > Run workflow y comprobá que termine en verde.
3. Recién cuando todo ande bien, y si estás seguro de que no hay nada más para rescatar, decidí qué hacer con el proyecto viejo.

## Si algo sale mal

Salvo donde diga otra cosa, el proyecto nuevo sigue vacío y podés volver a intentar.

| Dice | Qué hacer |
| --- | --- |
| `Faltan datos, o no sirven` | Al archivo del paso 1 le falta completar los que nombra |
| `Docker no está prendido` | Abrí Docker Desktop, esperá un minuto y repetí |
| `no se abre con esta clave` | La clave de cifrado no es la de estas copias. Fijate que no haya quedado un espacio |
| `No se pudo abrir el depósito` | Revisá los datos que empiezan con `BACKUP_STORE_` |
| `No se pudo abrir la base` | Revisá la contraseña y que la dirección sea la de **Session pooler** |
| `No se pudo entrar a los archivos de Supabase` | Revisá los datos que empiezan con `RESTORE_FILES_` |
| `No se pudieron subir los archivos` | Se cortó por la mitad. Creá otro proyecto y repetí desde el paso 3 |
| `incompleta o alterada`, o `está dañado o fue alterado` | Esa copia no sirve. Repetí con la fecha anterior |
| `Esa base ya tiene datos` | Solo se restaura en un proyecto recién creado. Hacé otro |
| `Eso es producción` | Pusiste los datos del proyecto viejo. Van los del nuevo |
| `No quedó igual a la copia` | No uses ese proyecto. Borralo, creá otro y repetí desde el paso 3 |

## Para practicar

Conviene hacer los pasos 1 y 2 una vez, sin apuro, antes de necesitarlos. No tocan los datos verdaderos ni gastan nada.
