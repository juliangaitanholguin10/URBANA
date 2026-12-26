from urbana import create_app

app = create_app()

if __name__ == '__main__':
    port = app.config['PORT']
    print(f'URBANA disponible en http://localhost:{port}')
    app.run(host='0.0.0.0', port=port)
