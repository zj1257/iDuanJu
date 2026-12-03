import SwiftUI

extension Shape {
    /// ShapeStyle.drop shadows require iOS 16. Only shadow the static fill on iOS 15.
    @ViewBuilder
    func compatShadowFill<S: ShapeStyle>(_ style: S, color: Color, radius: CGFloat, x: CGFloat = 0, y: CGFloat = 0) -> some View {
        if #available(iOS 16.0, *) {
            fill(style.shadow(.drop(color: color, radius: radius, x: x, y: y)))
        } else {
            fill(style).shadow(color: color, radius: radius, x: x, y: y)
        }
    }
}
