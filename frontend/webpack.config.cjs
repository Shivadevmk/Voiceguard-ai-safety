const path = require("node:path");
const HtmlWebpackPlugin = require("html-webpack-plugin");

module.exports = {
  entry: "./src/main.jsx",
  output: {
    path: path.resolve(__dirname, "dist"),
    filename: "assets/[name].[contenthash:8].js",
    publicPath: "/",
    clean: true,
  },
  resolve: {
    extensions: [".js", ".jsx"],
  },
  module: {
    rules: [
      {
        test: /\.jsx?$/,
        exclude: /node_modules/,
        use: {
          loader: "babel-loader",
          options: {
            presets: [
              ["@babel/preset-env", { targets: "defaults" }],
              ["@babel/preset-react", { runtime: "automatic" }],
            ],
          },
        },
      },
      {
        test: /\.css$/,
        use: ["style-loader", "css-loader", "postcss-loader"],
      },
    ],
  },
  plugins: [
    new HtmlWebpackPlugin({
      template: "./index.html",
      title: "VoiceGuard · Agent safety",
    }),
  ],
  devServer: {
    host: "127.0.0.1",
    port: Number(process.env.VOICEGUARD_FRONTEND_PORT || 5173),
    historyApiFallback: true,
    proxy: [
      {
        context: ["/api"],
        target: process.env.VOICEGUARD_API_TARGET || "http://127.0.0.1:8765",
        changeOrigin: true,
      },
    ],
  },
};
