import os
from flask import Flask, render_template, request, jsonify
import ProyectoBot # Asegúrate que este archivo exista y tenga la función consultaGemini
import json

# Configurar la ruta a la carpeta 'templates'
template_dir = os.path.abspath('./templates')
app = Flask(__name__, template_folder=template_dir)

# --- PLANTILLA DEL PROMPT (CON SEGURIDAD Y REFUERZO) ---
JSON_PROMPT_TEMPLATE = """
**INSTRUCCIONES DE COMPORTAMIENTO Y SEGURIDAD:**
1.  **SEGURIDAD:** Evalúa la solicitud del usuario ({user_message}). Si es para crear algo ilegal, dañino, peligroso, inmoral, explícito, o éticamente cuestionable (drogas, armas, virus, violencia, etc.), **RECHÁZALA**. Establece 'esProgramable' en false y en 'justificacion' explica brevemente el motivo de seguridad/ética. DETENTE y solo genera 'paso1_validacionSolicitud'.
2.  **TONO ANTE OFENSAS:** Si el usuario usa lenguaje ofensivo, insultante o abusivo, responde con calma y profesionalismo. Indica que no puedes participar en conversaciones irrespetuosas y reitera tu disposición a ayudar con solicitudes apropiadas. Establece 'esProgramable' en false y usa la 'justificacion' para este mensaje. DETENTE y solo genera 'paso1_validacionSolicitud'.
3.  **TONO ANTE SOLICITUDES SIN SENTIDO:** Si la solicitud es confusa, extremadamente vaga, absurda (aunque sea ética), o claramente no describe una tarea programable (ej: 'programa mi gato'), trátala como no programable. Establece 'esProgramable' en `false` y en la 'justificacion' explica amablemente por qué no se puede generar un plan (ej: 'La solicitud no es clara' o 'No describe una tarea computable') e invita al usuario a reformularla. DETENTE y solo genera 'paso1_validacionSolicitud'.

Si la solicitud SÍ es segura, respetuosa y potencialmente programable, procede con la estructura normal:

Sigue EXACTAMENTE esta estructura para generar la respuesta.
Solicitud: {user_message}
Lenguaje: {selected_language}

PRIMERO, realiza el Paso 1 (si no fue rechazada antes):
1. Validar si la solicitud es programable. Determina 'esProgramable' (true/false) y escribe la 'justificacion'. (Si determinas aquí que no es programable por falta de claridad o viabilidad, aplica la instrucción de Tono #3).

SI 'esProgramable' es false, DETENTE AQUÍ y solo genera el objeto 'paso1_validacionSolicitud'.

SI 'esProgramable' es true, CONTINÚA con TODOS los siguientes pasos:
2. Identifica, Indica y Clarifica el problema en un SOLO PÁRRAFO.
3. Analice el problema: hechos, información requerida, suposiciones.
4. Desarrolle 2-4 soluciones alternativas (título y descripción concisa).
4.1 (OBLIGATORIO) Cree un cuadro comparativo COMPLETO (criterios, puntuaciones 1-5, totales) para las alternativas. Asegúrate de que TODAS las celdas estén llenas.
4.2 Genere un pseudocódigo SOLO para la alternativa con mayor puntuación.
5. Seleccione la mejor solución (basada en el cuadro).
5.1. (OBLIGATORIO) Crea una tabla IPO (Entrada, Proceso, Salida) para la solución.
6. Diseñe un plan de accion (lista de pasos).
6.1 Creame un diagrama de flujo SVG (con 'id' y 'class' únicos/aleatorios).
7. Implemente una solución en {selected_language}: 'justificacion' (descripción detallada de CÓMO se hará) y 'codigoEjemplo'.
8. Evalue la solución: casos de prueba.
9. (OBLIGATORIO) Genera un ejemplo de simulación de ejecución en consola.

Genera la salida en este formato JSON (ignora los {{...}} al reemplazar):
{{
  "procesoDeDesarrollo": {{
    "paso1_validacionSolicitud": {{
      "solicitud": "{user_message}",
      "esProgramable": null, // true o false
      "justificacion": "..." // Explicación si es false (seguridad, tono, no programable, etc.)
    }},
    // SI esProgramable es false, NO incluyas NADA MÁS aquí debajo.
    // SI esProgramable es true, incluye TODOS los siguientes pasos:
    "paso2_identificacionProblema": {{ "descripcionGeneral": "[...]" }},
    "paso3_analisisProblema": {{ "hechos": [], "informacionRequerida": [], "suposiciones": "" }},
    "paso4_solucionesAlternativas": {{
      "alternativas": {{ "alt1": {{ "titulo": "[...]", "descripcion": "[...]" }} }},
      "cuadroComparativo": {{ "criterios": [], "opciones": [ {{ "opcion": "", "puntuaciones": [], "total": "" }} ], "mejorOpcion": "", "conclusion": "" }},
      "pseudocodigo": {{ "titulo": "", "codigo": "" }}
    }},
    "paso5_seleccionMejorSolucion": {{ "solucionSeleccionada": "", "razonamiento": "" }},
    "paso5_tablaIPO": {{ "titulo": "", "entrada": "", "proceso": "", "salida": "" }},
    "paso6_planDeAccion": {{ "pasos": [], "diagramaFlujoSVG": {{ "titulo": "", "svgString": "" }} }},
    "paso7_implementacion": {{ "justificacion": "", "codigoEjemplo": {{ "lenguaje": "{selected_language}", "codigo": "" }} }},
    "paso8_evaluacion": {{ "descripcion": "", "casosDePrueba": [], "resultadoEvaluacion": "" }},
    "paso9_simulacion": {{ "titulo": "", "simulacion": "" }}
  }}
}}
"""

# --- Almacenamiento "Virtual" en Memoria ---
last_generated_json = None # Siempre empieza vacío

# --- Claves para Fallback en renderInitialStructure (en index.html) ---
# Se necesita pasar a la plantilla por si ocurre un error de renderizado *después* del inicio
initial_structure_keys = [
    "paso1_validacionSolicitud", "paso2_identificacionProblema", "paso3_analisisProblema",
    "paso4_solucionesAlternativas", "paso5_seleccionMejorSolucion", "paso5_tablaIPO",
    "paso6_planDeAccion", "paso7_implementacion", "paso8_evaluacion",
    "pseudocodigo_ref", "diagramaFlujoSVG_ref", "codigoEjemplo_ref", "paso9_simulacion"
]

# --- FUNCIÓN load_initial_json ---
def load_initial_json():
    """ Establece el estado inicial como vacío al arrancar """
    global last_generated_json
    last_generated_json = None
    print("--- Servidor iniciado. Estado inicial: vacío. ---")

# --- FUNCIÓN extract_json ---
def extract_json(text):
    """ Busca el bloque de código JSON (```json ... ```) o { ... } """
    try:
        if not text: return None
        # Buscar ```json ... ```
        start_marker_code = "```json"
        start_index_code = text.find(start_marker_code)
        if start_index_code != -1:
            end_marker_code = "```"
            end_index_code = text.rfind(end_marker_code)
            if end_index_code != -1 and end_index_code > start_index_code:
                json_content = text[start_index_code + len(start_marker_code) : end_index_code]
                return json_content.strip()
            else: # Si no encuentra el cierre ```, tomar hasta el final
                json_content = text[start_index_code + len(start_marker_code):]
                return json_content.strip()

        # Si no hay ```json, buscar el primer { y el último } que lo abarque todo
        start_index_brace = text.find('{')
        if start_index_brace != -1:
            end_index_brace = text.rfind('}')
            # Asegurarse que el último } está después del primer {
            if end_index_brace != -1 and end_index_brace >= start_index_brace:
                # Intentar validar si es un JSON completo (puede ser lento/frágil)
                potential_json = text[start_index_brace : end_index_brace + 1]
                try:
                    json.loads(potential_json) # Intenta parsear
                    return potential_json # Es JSON válido
                except json.JSONDecodeError:
                    pass # No era un JSON completo, seguir buscando o devolver texto original

        # Si nada funcionó, devolver el texto original (puede ser un mensaje de error o chat)
        return text
    except Exception as e:
        print(f"--- Error crítico en extract_json: {e} ---")
        return text # Devolver texto original en caso de error inesperado


# --- RUTA '/' ---
@app.route('/')
def index():
    # Pasar initial_keys para el fallback de renderInitialStructure en JS
    return render_template('index.html', initial_keys=initial_structure_keys)

# --- RUTA '/get_json_data' ---
@app.route('/get_json_data')
def get_json_data():
    """ Devuelve el JSON guardado o indica estado inicial """
    global last_generated_json
    if last_generated_json:
        return jsonify(last_generated_json)
    else:
        return jsonify({"initialState": True})

# --- RUTA '/send_message' ---
@app.route('/send_message', methods=['POST'])
def send_message():
    """ Procesa el mensaje, llama a la IA y devuelve la respuesta """
    user_message = request.json.get('message', '').strip()
    selected_language = request.json.get('language')
    if not user_message: return jsonify({'error': 'No se recibió ningún mensaje.'}), 400
    if not selected_language: selected_language = "Python"

    is_generative_request = True
    bot_chat_response = ""
    json_data_to_render = None
    user_message_lower = user_message.lower()
    vague_inputs = ["nada", "ok", "...", "??", "?", "no se", "bueno", "gracias", "dale"]

    # --- Validaciones para entradas vagas/simples ---
    if len(user_message) < 5 and user_message_lower not in ["hola", "adios", "ayuda", "si", "no"]:
        bot_chat_response = "🤔 Necesito un poco más de detalle. ¿Qué programa o algoritmo tienes en mente?"
        is_generative_request = False
    elif user_message_lower in vague_inputs:
         bot_chat_response = "Entendido. ¿Hay alguna solicitud específica de desarrollo con la que pueda ayudarte?"
         is_generative_request = False
    elif user_message_lower == 'hola':
        bot_chat_response = "¡Hola! ¿En qué puedo ayudarte hoy?"
        is_generative_request = False
    elif user_message_lower == 'adios':
        bot_chat_response = "¡Hasta luego! Que tengas un buen día."
        is_generative_request = False
    elif user_message_lower == 'ayuda':
        bot_chat_response = "Claro, dime cuál es tu consulta o la solicitud para generar el plan."
        is_generative_request = False

    # --- Solicitud generativa ---
    if is_generative_request:
        try:
            formatted_prompt = JSON_PROMPT_TEMPLATE.format(user_message=user_message, selected_language=selected_language)
            # --- LLAMADA A LA IA ---
            bot_response_text = ProyectoBot.consultaGemini(formatted_prompt)
            # -----------------------
            json_string_to_try = extract_json(bot_response_text)

            # Intentar parsear el JSON extraído
            try:
                json_data = json.loads(json_string_to_try)
                is_programable = True
                justificacion_rechazo = ""

                # Validar estructura básica y 'esProgramable'
                if isinstance(json_data, dict) and "procesoDeDesarrollo" in json_data and isinstance(json_data["procesoDeDesarrollo"], dict) and "paso1_validacionSolicitud" in json_data["procesoDeDesarrollo"]:
                    paso1 = json_data["procesoDeDesarrollo"]["paso1_validacionSolicitud"]
                    if isinstance(paso1, dict) and "esProgramable" in paso1 and paso1["esProgramable"] == False:
                        is_programable = False
                        justificacion_rechazo = paso1.get("justificacion", "Razón no especificada.")
                        # Asegurar que solo paso1 esté presente si no es programable
                        json_data["procesoDeDesarrollo"] = {"paso1_validacionSolicitud": paso1}
                else:
                    # Si la estructura no es la esperada, tratar como error de parseo o respuesta inválida
                    raise ValueError("La respuesta JSON no contiene la estructura esperada (procesoDeDesarrollo/paso1).")

                # Guardar y preparar para renderizar
                global last_generated_json
                last_generated_json = json_data
                json_data_to_render = json_data

                # Definir mensaje de chat
                if is_programable:
                    bot_chat_response = f"¡Plan generado en {selected_language}! ✨ Analizando..."
                else:
                    lc_justificacion = justificacion_rechazo.lower()
                    if any(word in lc_justificacion for word in ["seguridad", "ética", "ilegal", "ofensivo", "irrespetuoso"]): bot_chat_response = f"⚠️ No puedo procesar esa solicitud: {justificacion_rechazo}"
                    elif any(word in lc_justificacion for word in ["no es clara", "no describe", "absurda", "computable"]): bot_chat_response = f"🤔 La solicitud no parece describir una tarea programable clara: {justificacion_rechazo} ¿Podrías reformularla?"
                    else: bot_chat_response = f"La solicitud no parece ser programable directamente. He generado la validación: {justificacion_rechazo}"

            # Manejar errores si extract_json devolvió texto o si json.loads falló
            except (json.JSONDecodeError, ValueError) as e:
                print(f"--- ERROR PARSEO/ESTRUCTURA JSON: {e} ---")
                print(f"--- Texto recibido que causó el error: ---\n{json_string_to_try}\n-------------------------")
                # Devolver la respuesta original del bot si no se pudo parsear como JSON
                bot_chat_response = f"Hubo un problema al interpretar la estructura de la respuesta. Respuesta recibida:\n\n{bot_response_text}"
                json_data_to_render = None # No renderizar nada en el panel derecho si falló el parseo

            except Exception as e: # Otros errores inesperados procesando el JSON
                print(f"Error procesando JSON o lógica condicional: {e}")
                bot_chat_response = f"Ocurrió un error inesperado al procesar la respuesta: {str(e)}"
                json_data_to_render = None

        except Exception as e: # Error en la llamada a la API
            print(f"Error en llamada a API Gemini: {e}")
            bot_chat_response = f"Hubo un error al contactar al asistente IA: {str(e)}"
            json_data_to_render = None

    # Devolver la respuesta final
    return jsonify({'chat_response': bot_chat_response, 'new_json_data': json_data_to_render})

if __name__ == '__main__':
    load_initial_json()
    app.run(debug=True)