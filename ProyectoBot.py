import google.generativeai as genai


def consultaGemini(mensaje):
    API_KEY = 'AIzaSyDr08Zhxo6w4-mMWbbA8AHzIIuyQG8CwcI'  # Pega tu clave copiada aquí
    genai.configure(api_key=API_KEY)

    model = genai.GenerativeModel('gemini-2.5-pro')
    response = model.generate_content(mensaje)
    return response.text