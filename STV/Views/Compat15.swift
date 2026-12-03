import SwiftUI
import UIKit

// iOS 15 backports. Keep native SwiftUI behavior on iOS 16 and later.
enum CompatSheetDetent: Hashable {
    case medium, large, height(CGFloat)

    @available(iOS 16.0, *)
    var native: PresentationDetent {
        switch self {
        case .medium: return .medium
        case .large: return .large
        case .height(let value): return .height(value)
        }
    }
}

enum CompatKeyboardDismissMode { case immediately, interactively, never }

extension View {
    @ViewBuilder
    func compatPresentationDetents(_ detents: Set<CompatSheetDetent>, indicator: Visibility = .automatic) -> some View {
        if #available(iOS 16.0, *) {
            self.presentationDetents(Set(detents.map(\.native)))
                .presentationDragIndicator(indicator)
        } else {
            // iOS 15 UIKit has medium/large detents, but no custom-height detents.
            self.background(CompatSheetConfiguration(detents: detents, indicator: indicator))
        }
    }

    @ViewBuilder
    func compatNavigationBarHidden(_ hidden: Bool = true) -> some View {
        if #available(iOS 16.0, *) { self.toolbar(hidden ? .hidden : .visible, for: .navigationBar) }
        else { self.navigationBarHidden(hidden) }
    }

    @ViewBuilder
    func compatTabBarHidden() -> some View {
        if #available(iOS 16.0, *) { self.toolbar(.hidden, for: .tabBar) }
        else { self } // RootTabView already owns the custom tab bar on iOS 15.
    }

    @ViewBuilder
    func compatToolbarColorScheme(_ scheme: ColorScheme?, forNavigationBar: Bool = true) -> some View {
        if #available(iOS 16.0, *) { self.toolbarColorScheme(scheme, for: .navigationBar) }
        else { self }
    }

    @ViewBuilder
    func compatScrollDismissesKeyboard(_ mode: CompatKeyboardDismissMode) -> some View {
        if #available(iOS 16.0, *) {
            switch mode {
            case .immediately: self.scrollDismissesKeyboard(.immediately)
            case .interactively: self.scrollDismissesKeyboard(.interactively)
            case .never: self.scrollDismissesKeyboard(.never)
            }
        } else { self.background(CompatScrollConfiguration(dismissMode: mode)) }
    }

    @ViewBuilder
    func compatScrollContentBackground(_ visibility: Visibility) -> some View {
        if #available(iOS 16.0, *) { self.scrollContentBackground(visibility) }
        else if visibility == .hidden { self.background(CompatScrollConfiguration(clearBackground: true)) }
        else { self }
    }

    @ViewBuilder
    func compatHideScrollIndicators() -> some View {
        if #available(iOS 16.0, *) { self.scrollIndicators(.hidden) }
        else { self.background(CompatScrollConfiguration(hideIndicators: true)) }
    }

    @ViewBuilder
    func compatScrollDisabled(_ disabled: Bool) -> some View {
        if #available(iOS 16.0, *) { self.scrollDisabled(disabled) }
        else { self.background(CompatScrollConfiguration(scrollDisabled: disabled)) }
    }

    /// Preserve position-aware taps on iOS 15 without replacing the page's swipe gesture.
    @ViewBuilder
    func compatOnTapLocation(_ action: @escaping (CGPoint) -> Void) -> some View {
        if #available(iOS 16.0, *) {
            self.onTapGesture(coordinateSpace: CoordinateSpace.local, perform: action)
        } else {
            self.simultaneousGesture(DragGesture(minimumDistance: 0).onEnded { value in
                guard hypot(value.translation.width, value.translation.height) < 8 else { return }
                action(value.startLocation)
            })
        }
    }

    @ViewBuilder
    func compatPersistentSystemOverlays(_ visibility: Visibility) -> some View {
        if #available(iOS 16.0, *) { self.persistentSystemOverlays(visibility) }
        else { self } // iOS 15 keeps the system-managed home indicator; no private APIs.
    }
}

private struct CompatSheetConfiguration: UIViewControllerRepresentable {
    let detents: Set<CompatSheetDetent>
    let indicator: Visibility

    final class Controller: UIViewController {
        var configure: (UIViewController) -> Void = { _ in }
        override func didMove(toParent parent: UIViewController?) {
            super.didMove(toParent: parent)
            configure(self)
        }
        override func viewDidAppear(_ animated: Bool) {
            super.viewDidAppear(animated)
            configure(self)
        }
    }

    func makeUIViewController(context: Context) -> Controller {
        let controller = Controller()
        controller.view.backgroundColor = .clear
        return controller
    }

    func updateUIViewController(_ controller: Controller, context: Context) {
        let configure: (UIViewController) -> Void = { child in
            var owner: UIViewController? = child
            while let current = owner {
                if let sheet = current.sheetPresentationController, current.presentingViewController != nil {
                    // Fixed heights map to medium; include large so overflowing content remains reachable.
                    var native: [UISheetPresentationController.Detent] = []
                    if detents.contains(.medium) || detents.contains(where: {
                        if case .height = $0 { return true }; return false
                    }) { native.append(.medium()) }
                    if detents.contains(.large) || native.isEmpty || detents.contains(where: {
                        if case .height = $0 { return true }; return false
                    }) { native.append(.large()) }
                    sheet.detents = native
                    sheet.prefersGrabberVisible = indicator == .visible
                    sheet.preferredCornerRadius = 28
                    return
                }
                owner = current.parent
            }
        }
        controller.configure = configure
        DispatchQueue.main.async { configure(controller) }
    }
}

private struct CompatScrollConfiguration: UIViewRepresentable {
    var dismissMode: CompatKeyboardDismissMode? = nil
    var clearBackground = false
    var hideIndicators = false
    var scrollDisabled: Bool? = nil

    final class Probe: UIView {
        var configure: (UIView) -> Void = { _ in }
        override func didMoveToWindow() {
            super.didMoveToWindow()
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }; self.configure(self)
            }
        }
    }

    func makeUIView(context: Context) -> Probe {
        let probe = Probe()
        probe.isUserInteractionEnabled = false
        return probe
    }

    func updateUIView(_ probe: Probe, context: Context) {
        probe.configure = { view in
            func firstScroll(in root: UIView) -> UIScrollView? {
                if let scroll = root as? UIScrollView { return scroll }
                for child in root.subviews {
                    if let scroll = firstScroll(in: child) { return scroll }
                }
                return nil
            }
            // Search only the local hosting subtree, never UITableView.appearance().
            var ancestor = view.superview
            for _ in 0..<5 {
                guard let current = ancestor else { break }
                if let scroll = firstScroll(in: current) {
                    if let dismissMode {
                        switch dismissMode {
                        case .immediately: scroll.keyboardDismissMode = .onDrag
                        case .interactively: scroll.keyboardDismissMode = .interactive
                        case .never: scroll.keyboardDismissMode = .none
                        }
                    }
                    if clearBackground { scroll.backgroundColor = .clear }
                    if hideIndicators {
                        scroll.showsVerticalScrollIndicator = false
                        scroll.showsHorizontalScrollIndicator = false
                    }
                    if let scrollDisabled { scroll.isScrollEnabled = !scrollDisabled }
                    return
                }
                ancestor = current.superview
            }
        }
        DispatchQueue.main.async { probe.configure(probe) }
    }
}
