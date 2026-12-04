# Reto de Bolsa · Cómo publicar la app (una sola vez, unos 20 minutos)

La app vive gratis en **Streamlit Community Cloud** y guarda los datos en una **hoja de Google** que tú puedes abrir y corregir.

## 1. La hoja de Google (donde se guardan los datos)
1. Crea una hoja de cálculo vacía en Google Drive y llámala "Reto de Bolsa 2027".
2. Copia su ID: es el texto entre `/d/` y `/edit` en el enlace.
3. Entra a https://console.cloud.google.com, crea un proyecto ("reto-bolsa") y activa la **Google Sheets API** y la **Google Drive API**.
4. En "IAM y administración > Cuentas de servicio" crea una cuenta de servicio y descarga su clave en formato **JSON**.
5. Comparte la hoja con el correo de la cuenta de servicio (termina en `iam.gserviceaccount.com`) como **Editor**.

## 2. Publicar la app
1. El repositorio ya existe: https://github.com/mgonzaleztark-star/reto-bolsa-finanzas (privado).
2. Entra a https://share.streamlit.io con tu cuenta de GitHub (autoriza el acceso a repositorios privados), elige "Create app", el repositorio `reto-bolsa-finanzas`, la rama `main` y el archivo `app.py`.
3. En **Advanced settings > Secrets** pega el contenido de `.streamlit/secrets.toml.example` con tus datos: contraseña del docente, ID de la hoja y los campos del JSON.
4. Deploy. La app crea sola las pestañas de la hoja la primera vez.

## 3. Antes de la primera clase (13 de enero)
- Entra como **Docente**, pestaña **Alumnos**: agrega a los 8 alumnos con usuario, nombre, PIN y equipo.
- Pestaña **Ajustes**: revisa la tasa de CETES de la última subasta (banxico.org.mx) y la fecha de inicio.
- Pestaña **Emisoras y precios**: revisa que todas las emisoras tengan precio. Si alguna sale "sin dato", captura su precio a mano o quítala de la lista.

## Cada miércoles
- **Campana**: "Abrir campana de apertura" (10 minutos). Al terminar el tiempo se cierra sola.
- Los alumnos entran con su usuario y PIN desde el celular y operan.

## Al final del reto (30 de marzo)
- En **Emisoras y precios**, "Congelar valuación final con los precios actuales" y descarga las bitácoras en **Bitácoras**.

## Para probarla en tu computadora (opcional)
```
pip install -r requirements.txt
ADMIN_PASSWORD=profe BOLSA_MOCK_PRICES=1 streamlit run app.py
```
Sin secrets, guarda los datos en la carpeta `data/`. `BOLSA_MOCK_PRICES=1` usa precios de prueba.
