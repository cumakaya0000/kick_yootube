import QtQuick
import QtMultimedia
Rectangle {
    color: "#0b0b0e"
    VideoOutput { objectName: "vo"; anchors.fill: parent; fillMode: VideoOutput.PreserveAspectFit }
}
